"""Paper trading: replay a strategy over ONE league's recorded Divine prices. Everything here is SIMULATED (D-001);
nothing is sent to the game or the trade site.

No look-ahead: the strategy at point i sees only series[:i+1] and its order fills at point i+1's price, moved
against us by half the spread plus slippage (an ESTIMATED cost). Performance from too few points or trades is
flagged `unvalidated`.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from poe2_lightning import analytics, portfolio
from poe2_lightning.leagues import league_select
from poe2_lightning.models import Asset, PaperTradingSession, PriceHistory, QualityStatus, SimulatedTransaction

BUY, SELL = "BUY", "SELL"
MIN_TRADES = 5  # fewer closed round trips -> win rate / return are unvalidated
SPREAD_PCT, SLIPPAGE_PCT = 2.0, 0.5  # ESTIMATED defaults; pass the CX spread_pct when known


def trend_strategy(window: int = 6):
    """BUY when the trailing `window` points trend UP, SELL when DOWN (analytics.trend), else hold."""
    def decide(history):
        d = analytics.trend(history[-window:])["direction"]
        return BUY if d == analytics.UP else SELL if d == analytics.DOWN else None
    return decide


def simulate(series: list[tuple[datetime, float]], strategy, starting_divine: float,
             spread_pct: float = SPREAD_PCT, slippage_pct: float = SLIPPAGE_PCT) -> dict:
    """All-in / all-out on one asset. Pure. Returns trades, equity curve (marked at the raw price), round trips."""
    cash, qty, cost_basis = starting_divine, 0.0, 0.0
    trades, equity, closed = [], [], []
    adverse = (spread_pct / 2 + slippage_pct) / 100
    for i, (ts, price) in enumerate(series):
        equity.append((ts, cash + qty * price))
        if i + 1 == len(series):
            break
        signal = strategy(series[:i + 1])  # the strategy never sees series[i+1:]
        fill_ts, mid = series[i + 1]
        if signal == BUY and qty == 0 and cash > 0:
            fill = mid * (1 + adverse)
            qty, cost_basis, cash = cash / fill, cash, 0.0
            trades.append(dict(ts=fill_ts, side=BUY, quantity=qty, price_divine=fill, cost_divine=qty * (fill - mid)))
        elif signal == SELL and qty > 0:
            fill = mid * (1 - adverse)
            cash = qty * fill
            trades.append(dict(ts=fill_ts, side=SELL, quantity=-qty, price_divine=fill,
                               cost_divine=qty * (mid - fill)))
            closed.append(cash - cost_basis)
            qty = 0.0
    return dict(trades=trades, equity=equity, round_trips=closed, open_quantity=qty)


def performance(equity: list[tuple[datetime, float]], round_trips: list[float]) -> dict:
    """Return %, max drawdown %, win rate over closed round trips. Pure."""
    if not equity or equity[0][1] <= 0:
        return dict(return_pct=None, max_drawdown_pct=None, win_rate=None, trades=len(round_trips),
                    points=len(equity), unvalidated=True)
    peak, mdd = equity[0][1], 0.0
    for _, v in equity:
        peak = max(peak, v)
        mdd = max(mdd, (peak - v) / peak)
    return dict(return_pct=round((equity[-1][1] / equity[0][1] - 1) * 100, 4),
                max_drawdown_pct=round(mdd * 100, 4),
                win_rate=round(sum(p > 0 for p in round_trips) / len(round_trips), 4) if round_trips else None,
                trades=len(round_trips), points=len(equity),
                unvalidated=len(round_trips) < MIN_TRADES or len(equity) < analytics.FULL_POINTS)


def divine_series(session: Session, league_id: int, asset_id: int, now: datetime | None = None):
    """One league's poe.ninja points for an asset, valued in Divine, up to `now` (never later)."""
    # ponytail: only rows already in Divine (live-league primary); convert other references if ever needed
    q = (league_select(PriceHistory, league_id).where(PriceHistory.asset_id == asset_id,
                                                      PriceHistory.reference_currency == "divine",
                                                      PriceHistory.ts <= (now or datetime.now(UTC)))
         .order_by(PriceHistory.ts, PriceHistory.id))
    return [(p.ts, p.value) for p in session.scalars(q)]


def run_paper(session: Session, league_id: int, asset_id: int, name: str, starting_divine: float = 100.0,
              window: int = 6, spread_pct: float = SPREAD_PCT, slippage_pct: float = SLIPPAGE_PCT,
              now: datetime | None = None) -> dict:
    """Simulate the trend strategy on one asset in one league; store the session and its SIMULATED fills."""
    now = now or datetime.now(UTC)
    sim = simulate(divine_series(session, league_id, asset_id, now), trend_strategy(window), starting_divine,
                   spread_pct, slippage_pct)
    s = PaperTradingSession(league_id=league_id, name=name, created_at=now, starting_divine=starting_divine,
                            params=dict(asset_id=asset_id, strategy="trend", window=window, spread_pct=spread_pct,
                                        slippage_pct=slippage_pct))
    session.add(s)
    session.flush()
    session.add_all(SimulatedTransaction(league_id=league_id, session_id=s.id, ts=t["ts"], asset_id=asset_id,
                                         quantity=t["quantity"], price_divine=t["price_divine"],
                                         cost_divine=t["cost_divine"]) for t in sim["trades"])
    session.commit()
    return dict(session_id=s.id, league_id=league_id, quality_status=QualityStatus.SIMULATED,
                cost_status=QualityStatus.ESTIMATED, trades=sim["trades"],
                performance=performance(sim["equity"], sim["round_trips"]))


def paper_balances(session: Session, league_id: int, session_id: int, now: datetime | None = None) -> dict:
    """Virtual cash + holdings of one paper session, valued at the league's newest rates. Always SIMULATED."""
    s = session.scalar(league_select(PaperTradingSession, league_id).where(PaperTradingSession.id == session_id))
    if s is None:
        raise ValueError(f"paper session {session_id} is not in league {league_id}")
    cash, held = s.starting_divine, {}
    for t in session.scalars(league_select(SimulatedTransaction, league_id).where(
            SimulatedTransaction.session_id == session_id)):
        cash -= t.quantity * t.price_divine
        held[t.asset_id] = held.get(t.asset_id, 0.0) + t.quantity
    held = {a: q for a, q in held.items() if abs(q) > 1e-12}
    names = dict(session.execute(select(Asset.id, Asset.name).where(Asset.id.in_(held))).all())
    exalted = session.scalar(select(Asset.id).where(Asset.source_key == portfolio.EXALTED))
    rates = portfolio.divine_rates(session, league_id, now)
    v = portfolio.value_holdings(held, rates, names, exalted)
    total, ex = cash + v["total_divine"], rates.get(exalted)
    return dict(league_id=league_id, session_id=session_id, quality_status=QualityStatus.SIMULATED,
                cash_divine=round(cash, 6), equity_divine=round(total, 6),
                equity_exalted=round(total / ex["divine"], 4) if ex else None, **v)
