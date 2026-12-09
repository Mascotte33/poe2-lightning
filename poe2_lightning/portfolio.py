"""Portfolio manager: manual entries (the user records what they hold; nothing trades, D-001), valued in Divine
with Exalted as a secondary view (D-007).

Divine rates come from ONE league's own data: the newest poe.ninja value (any reference currency, divided by
the Divine line in that reference), else the newest CX pair against Divine. A value built from a STALE or
ESTIMATED/SIMULATED input carries that label; an unpriced holding is listed with value None, never guessed.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from poe2_lightning import market
from poe2_lightning.ingest import FRESH, STALE, get_source, read_status
from poe2_lightning.leagues import league_select
from poe2_lightning.models import Asset, CurrencyRate, Portfolio, PortfolioBalance, PriceHistory, Transaction
from poe2_lightning.signals import CX_TO_NINJA, cx_to_ninja

DIVINE, EXALTED = "ninja:divine", "ninja:exalted"
_CX_DIVINE = next(f"cx:{p}" for p, n in CX_TO_NINJA.items() if f"ninja:{n}" == DIVINE)
_RANK = {FRESH: 0, STALE: 1}


def worst(statuses) -> str:
    """FRESH, or STALE if any input reads STALE."""
    return max(statuses, key=lambda s: _RANK.get(s, 0), default=FRESH)


def _rate(value, status, low, source):
    return dict(divine=value, status=STALE if status == STALE else FRESH, estimated=low, source=source)


def divine_rates(session: Session, league_id: int, now: datetime | None = None) -> dict[int, dict]:
    """{asset_id: {divine (per unit), status FRESH/STALE, estimated (ESTIMATED/SIMULATED input), source}}."""
    now, src = now or datetime.now(UTC), market._sources(session)
    latest = {}  # asset_id -> (PriceHistory, source_key); ordered by ts, so the newest wins
    q = (league_select(PriceHistory, league_id).join(Asset, Asset.id == PriceHistory.asset_id)
         .add_columns(Asset.source_key).order_by(PriceHistory.ts, PriceHistory.id))
    for p, key in session.execute(q):
        latest[p.asset_id] = (p, key)
    divine_in = {p.reference_currency: (p, key) for p, key in latest.values() if key == DIVINE}
    rates = {}
    for aid, (p, key) in latest.items():
        # value is in p.reference_currency; Divine's own line in that reference converts it (1 if ref is divine)
        d = divine_in.get(p.reference_currency)
        per_divine = 1.0 if p.reference_currency == "divine" else d[0].value if d else None
        if not per_divine:
            continue
        inputs = [p] + ([d[0]] if d and p.reference_currency != "divine" else [])
        rates[aid] = _rate(p.value / per_divine, worst(read_status(i.quality_status, i.ts, src[i.source_id], now)
                                                       for i in inputs),
                           any(i.quality_status in market._LOW_QUALITY for i in inputs), "poe.ninja")
    keys = dict(session.execute(select(Asset.source_key, Asset.id)).all())
    for k in (DIVINE, _CX_DIVINE):  # 1 Divine = 1 Divine, whatever the market says
        if k in keys:
            rates[keys[k]] = _rate(1.0, FRESH, False, "definition")
    for p, n in cx_to_ninja(session).items():  # a CX asset is the same currency as its poe.ninja line
        ninja_key, cx_key = f"ninja:{n}", f"cx:{p}"
        if cx_key in keys and keys.get(ninja_key) in rates:
            rates.setdefault(keys[cx_key], rates[keys[ninja_key]])
    _cx_rates(session, league_id, keys, rates, now)
    return rates


def _cx_rates(session, league_id, keys, rates, now):
    """Fill unpriced assets from the newest priced CX pair against Divine (ratio = quote per 1 base)."""
    div = keys.get(_CX_DIVINE)
    if div is None:
        return
    src = get_source(session, "cx_history")
    q = (league_select(CurrencyRate, league_id)
         .where((CurrencyRate.base_asset_id == div) | (CurrencyRate.quote_asset_id == div),
                CurrencyRate.ratio_low.is_not(None), CurrencyRate.ratio_high.is_not(None))
         .order_by(CurrencyRate.ts.desc(), CurrencyRate.id.desc()))
    for r in session.scalars(q):
        mid = (r.ratio_low + r.ratio_high) / 2
        other, divine = (r.base_asset_id, mid) if r.quote_asset_id == div else (r.quote_asset_id, 1 / mid)
        if other not in rates and mid:
            rates[other] = _rate(divine, read_status(r.quality_status, r.ts, src, now),
                                 r.quality_status in market._LOW_QUALITY, "cx")


def create_portfolio(session: Session, league_id: int, name: str, now: datetime | None = None) -> Portfolio:
    p = Portfolio(league_id=league_id, name=name, created_at=now or datetime.now(UTC))
    session.add(p)
    session.commit()
    return p


def record(session: Session, league_id: int, portfolio_id: int, asset_id: int, quantity: float,
           price_divine: float | None = None, note: str | None = None, ts: datetime | None = None) -> Transaction:
    """Manual entry: +quantity adds, -quantity removes. The balance moves with it; it can't go below zero."""
    if not quantity:
        raise ValueError("quantity must be non-zero")
    if session.scalar(league_select(Portfolio, league_id).where(Portfolio.id == portfolio_id)) is None:
        raise ValueError(f"portfolio {portfolio_id} is not in league {league_id}")
    bal = session.scalar(league_select(PortfolioBalance, league_id).where(
        PortfolioBalance.portfolio_id == portfolio_id, PortfolioBalance.asset_id == asset_id))
    if bal is None:
        bal = PortfolioBalance(league_id=league_id, portfolio_id=portfolio_id, asset_id=asset_id, quantity=0.0)
        session.add(bal)
    if bal.quantity + quantity < -1e-9:
        session.rollback()
        raise ValueError(f"would hold {bal.quantity + quantity} of asset {asset_id}")
    bal.quantity += quantity
    t = Transaction(league_id=league_id, portfolio_id=portfolio_id, ts=ts or datetime.now(UTC), asset_id=asset_id,
                    quantity=quantity, price_divine=price_divine, note=note)
    session.add(t)
    session.commit()
    return t


def value_holdings(holdings: dict[int, float], rates: dict[int, dict], names: dict[int, str],
                   exalted_id: int | None) -> dict:
    """Value {asset_id: quantity} in Divine, plus the Exalted view. Pure; `unpriced` holdings add nothing."""
    rows, flags = [], set()
    for aid, qty in sorted(holdings.items()):
        r = rates.get(aid)
        row = dict(asset_id=aid, name=names.get(aid), quantity=qty, divine_each=r and r["divine"],
                   value_divine=r and qty * r["divine"], status=r["status"] if r else "UNPRICED",
                   estimated=bool(r and r["estimated"]), source=r and r["source"])
        rows.append(row)
        if r is None:
            flags.add("UNPRICED")
        else:
            flags |= {STALE} if r["status"] == STALE else set()
            flags |= {"ESTIMATED"} if r["estimated"] else set()
    total = sum(r["value_divine"] or 0.0 for r in rows)
    ex = rates.get(exalted_id) if exalted_id is not None else None
    if ex is None:
        flags.add("NO_EXALTED_RATE")
    else:
        flags |= {STALE} if ex["status"] == STALE else set()
    return dict(rows=rows, total_divine=round(total, 6),
                total_exalted=round(total / ex["divine"], 4) if ex else None, flags=sorted(flags))


def balances(session: Session, league_id: int, portfolio_id: int, now: datetime | None = None) -> dict:
    """A portfolio's holdings in one league, valued in Divine (and Exalted) at that league's newest rates."""
    held = {b.asset_id: b.quantity for b in session.scalars(league_select(PortfolioBalance, league_id).where(
        PortfolioBalance.portfolio_id == portfolio_id)) if b.quantity}
    names = dict(session.execute(select(Asset.id, Asset.name).where(Asset.id.in_(held))).all())
    exalted = session.scalar(select(Asset.id).where(Asset.source_key == EXALTED))
    return dict(league_id=league_id, portfolio_id=portfolio_id,
                **value_holdings(held, divine_rates(session, league_id, now), names, exalted))
