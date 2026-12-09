"""Phase 6 signals, all inside ONE league: demand (price up while listings down), build watch, CX vs poe.ninja
arbitrage. Each row carries a confidence 0–1 plus flags saying why it is lower.

Every query starts from leagues.league_select via market helpers; a league's rows are only ever compared with the
same league's rows (cross-league price differences are not arbitrage). Signals are indicative; nothing trades (D-001).
"""

from datetime import UTC, datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from poe2_lightning import analytics, market
from poe2_lightning.ingest import FRESH, STALE, UNAVAILABLE, _utc, read_status, source_freshness
from poe2_lightning.leagues import league_select
from poe2_lightning.models import Asset, PriceHistory
from poe2_lightning.scout import UNIQUE_TYPES

# ponytail: fixed thresholds for every pair; per-currency calibration if they misflag
WIDE_SPREAD_PCT = 10.0  # CX (high-low)/low above this -> WIDE_SPREAD
SPIKE_PCT = 20.0        # demand_spikes: latest price this % above its own baseline median
LOW_VOLUME = 10.0       # CX units of base traded in the window below this -> LOW_VOLUME
# CX metadata path -> poe.ninja exchange id. Evidence: ninja item `image` file name == CX path basename
# (tests/fixtures/ninja_exchange_currency.json). Verified seed; cx_to_ninja adds the pairs collected data shows.
_RANK = {FRESH: 0, STALE: 1, UNAVAILABLE: 2}
CX_TO_NINJA = {
    "Metadata/Items/Currency/CurrencyModValues": "divine",
    "Metadata/Items/Currency/CurrencyAddModToRare": "exalted",
    "Metadata/Items/Currency/CurrencyRerollRare": "chaos",
    "Metadata/Items/Currency/CurrencyUpgradeToRare": "alch",
    "Metadata/Items/Currency/CurrencyAddModToMagic": "aug",  # tiers share the icon; base tier pinned
    "Metadata/Items/Currency/CurrencyUpgradeMagicToRare": "regal",
    "Metadata/Items/Currency/CurrencyUpgradeToMagic": "transmute",
}


def cx_to_ninja(session: Session) -> dict[str, str]:
    """CX path -> poe.ninja exchange id: CX_TO_NINJA plus every pair the stored poe.ninja image names give
    (Asset.cx_name == CX path basename), when exactly one CX asset and one poe.ninja asset have that basename."""
    cx: dict[str, list[str]] = {}
    for (k,) in session.execute(select(Asset.source_key).where(Asset.category == "cx")):
        cx.setdefault(k.rsplit("/", 1)[-1], []).append(k.removeprefix("cx:"))
    ninja: dict[str, list[str]] = {}
    for k, n in session.execute(select(Asset.source_key, Asset.cx_name).where(Asset.cx_name.is_not(None))):
        ninja.setdefault(n, []).append(k.removeprefix("ninja:"))
    # Tiers/levels share one icon (Orb of Augmentation, Greater…, Perfect…), so a basename shared on either side is no match.
    found = {cx[n][0]: ks[0] for n, ks in ninja.items() if len(ks) == 1 and len(cx.get(n, ())) == 1}
    return found | CX_TO_NINJA


def confidence(base: float, freshness: str, low_quality: bool, flags: list[str]) -> dict:
    """Scale `base` (0–1) by source freshness; STALE/UNAVAILABLE/ESTIMATED/SIMULATED inputs cap it at 0.5."""
    if freshness != FRESH:
        flags.append(freshness)
    if low_quality:
        flags.append("ESTIMATED")
    c = max(0.0, min(1.0, base)) * analytics.FRESHNESS_FACTOR[freshness]
    if freshness != FRESH or low_quality:
        c = min(c, 0.5)
    return dict(confidence=round(c, 3), flags=flags)


def _demand_row(session, cache, a, obs, league_id, now):
    last, _ = obs[-1]
    price = analytics.trend([(p.ts, p.value) for p, _ in obs])
    listings = analytics.trend([(p.ts, float(p.listing_count)) for p, _ in obs if p.listing_count is not None])
    demand = price["direction"] == analytics.UP and listings["direction"] == analytics.DOWN
    flags = [] if min(price["points"], listings["points"]) >= analytics.FULL_POINTS else ["FEW_POINTS"]
    base = (min(price["points"], listings["points"]) / analytics.FULL_POINTS
            * min(price["r2"] or 0.0, listings["r2"] or 0.0))
    return dict(asset_id=a.id, name=a.name, category=a.category, league_id=league_id, value=last.value,
                reference_currency=last.reference_currency, ts=last.ts, listing_count=last.listing_count,
                price_trend=price, listing_trend=listings, demand=demand,
                **confidence(base, market._freshness(session, cache, obs, league_id, now),
                             any(p.quality_status in market._LOW_QUALITY for p, _ in obs), flags))


def demand_signals(session: Session, league_id: int, category: str | None = None, hours: int = 48,
                   limit: int = 50, offset: int = 0, now: datetime | None = None) -> list[dict]:
    """Assets in one league whose price trends UP while listing count trends DOWN. Needs listing counts,
    so only poe.ninja unique categories qualify today (exchange rows carry volume, not listings)."""
    market._check_page(limit, offset)
    now, cache = now or datetime.now(UTC), {}
    rows = [r for a, obs in market._series_by_asset(session, league_id, category, now - timedelta(hours=hours)).items()
            if (r := _demand_row(session, cache, a, obs, league_id, now))["demand"]]
    rows.sort(key=lambda d: (-d["confidence"], -d["price_trend"]["pct_per_day"], d["name"], d["asset_id"]))
    return rows[offset:offset + limit]


def demand_spikes(session: Session, league_id: int, recent_hours: int = 6, baseline_hours: int = 48,
                  now: datetime | None = None) -> list[dict]:
    """Assets whose latest price jumped >= SPIKE_PCT over their own baseline median (points older than
    `recent_hours`, within `baseline_hours`). Sudden-demand check; needs >= 3 baseline points per asset."""
    now = now or datetime.now(UTC)
    cut, out = now - timedelta(hours=recent_hours), []
    for a, obs in market._series_by_asset(session, league_id, None, now - timedelta(hours=baseline_hours)).items():
        base = [p for p, _ in obs if _utc(p.ts) < cut]
        last = obs[-1][0]
        if len(base) < 3 or _utc(last.ts) < cut:
            continue
        med = median(p.value for p in base)
        if not med or (pct := (last.value - med) / med * 100) < SPIKE_PCT:
            continue
        lc = median(p.listing_count for p in base if p.listing_count is not None) if any(
            p.listing_count is not None for p in base) else None
        out.append(dict(asset_id=a.id, name=a.name, category=a.category, league_id=league_id, value=last.value,
                        baseline=med, change_pct=round(pct, 1), reference_currency=last.reference_currency,
                        listings=last.listing_count, baseline_listings=lc, ts=last.ts))
    return sorted(out, key=lambda d: -d["change_pct"])


def build_watch(session: Session, league_id: int, build: dict, hours: int = 48,
                now: datetime | None = None) -> list[dict]:
    """Market rows for an imported build's uniques (builds.import_build) in one league; unpriced ones listed too."""
    now, cache = now or datetime.now(UTC), {}
    names = build["uniques"]
    series = market._series_by_asset(session, league_id, None, now - timedelta(hours=hours), names)
    rows = [_demand_row(session, cache, a, obs, league_id, now) for a, obs in series.items()
            if a.category in UNIQUE_TYPES.values()]
    priced = {r["name"] for r in rows}
    rows += [dict(name=n, league_id=league_id, value=None, demand=False, confidence=0.0, flags=["NO_PRICE"])
             for n in names if n not in priced]
    return sorted(rows, key=lambda d: (d["name"], d.get("asset_id") or 0))


def _ninja_latest(session, league_id, keys, now):
    """{ninja key: (value, reference_currency, status, low_quality)} newest point per asset in one league."""
    src, out = market._sources(session), {}
    q = (league_select(PriceHistory, league_id).join(Asset, Asset.id == PriceHistory.asset_id)
         .add_columns(Asset.source_key).where(Asset.source_key.in_(keys)).order_by(PriceHistory.ts))
    for p, key in session.execute(q):
        out[key] = (p.value, p.reference_currency, read_status(p.quality_status, p.ts, src[p.source_id], now),
                    p.quality_status in market._LOW_QUALITY)
    return out


def arbitrage(session: Session, league_id: int, hours: int = 24, now: datetime | None = None) -> list[dict]:
    """CX mid ratio vs the ratio implied by poe.ninja values, same league only. edge_pct > 0: CX pays more quote
    per base than poe.ninja implies. Indicative: both sides are hourly aggregates, not a live order book."""
    now = now or datetime.now(UTC)
    pairs = market.currency_analysis(session, league_id, hours, limit=market.MAX_PAGE, now=now)
    keys = dict(session.execute(select(Asset.id, Asset.source_key).where(Asset.category == "cx")).all())
    twin = cx_to_ninja(session)
    ids = {aid: twin.get(k.removeprefix("cx:")) for aid, k in keys.items()}
    ninja = _ninja_latest(session, league_id, [f"ninja:{n}" for n in ids.values() if n], now)
    refs = {ref for _, ref, _, _ in ninja.values()}
    # CX collects globally (league_id None); poe.ninja per league
    statuses_src = [source_freshness(session, "cx_history", None, now),
                    source_freshness(session, "ninja_exchange", league_id, now)]
    out = []
    for pr in pairs:
        b, q = ids.get(pr["base_asset_id"]), ids.get(pr["quote_asset_id"])
        if not b or not q or pr["mid"] is None:
            continue
        sides = []
        for n in (b, q):
            if f"ninja:{n}" in ninja:
                sides.append(ninja[f"ninja:{n}"])
            elif n in refs:  # the reference currency itself has no line: worth exactly 1 of itself
                sides.append((1.0, n, FRESH, False))
        if len(sides) != 2 or sides[0][1] != sides[1][1] or not sides[1][0]:
            continue  # one side unpriced in this league, or priced in different references
        implied = sides[0][0] / sides[1][0]
        flags = []
        spread = pr["spread_pct"]
        base = 1.0
        if spread is None or spread > WIDE_SPREAD_PCT:
            flags.append("WIDE_SPREAD")
            base *= 0.5
        if pr["volume"] < LOW_VOLUME:
            flags.append("LOW_VOLUME")
            base *= 0.7
        statuses = [pr["status"], *(s for _, _, s, _ in sides), *statuses_src]
        freshness = max((x for x in statuses if x in _RANK), key=_RANK.get, default=FRESH)  # worst wins
        out.append(dict(league_id=league_id, base=pr["base"], quote=pr["quote"], ninja_base=b, ninja_quote=q,
                        cx_mid=pr["mid"], cx_ts=pr["ts"], ninja_implied=round(implied, 6),
                        edge_pct=round((pr["mid"] - implied) / implied * 100, 4), spread_pct=spread,
                        cx_volume=pr["volume"], reference_currency=sides[0][1],
                        **confidence(base, freshness, any(low for *_, low in sides), flags)))
    out.sort(key=lambda d: (-abs(d["edge_pct"]), d["base"], d["quote"]))
    return out
