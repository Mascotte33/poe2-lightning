"""League-scoped market reads: categories, price history, latest snapshot, CX currency analysis, scanner, forecast.

Every read of a league-dependent table starts from leagues.league_select; nothing compares leagues.
Rows carry `status`: the stored quality, or STALE once older than the source threshold (computed, never stored).
"""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import median

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from poe2_lightning import analytics
from poe2_lightning.ingest import FRESH, STALE, get_source, read_status, source_freshness
from poe2_lightning.leagues import league_select
from poe2_lightning.models import Asset, CurrencyRate, DataSource, PriceHistory, QualityStatus
from poe2_lightning.ninja import EXCHANGE_TYPES
from poe2_lightning.scout import UNIQUE_TYPES

MAX_PAGE = 500
CATEGORY_SOURCE = {**dict.fromkeys(EXCHANGE_TYPES, "ninja_exchange"), **dict.fromkeys(UNIQUE_TYPES.values(), "scout_unique"),
                   "cx": "cx_history"}
_LOW_QUALITY = {QualityStatus.ESTIMATED, QualityStatus.SIMULATED}


def _check_page(limit, offset):
    if not 1 <= limit <= MAX_PAGE or offset < 0:
        raise ValueError(f"limit must be 1..{MAX_PAGE}, offset >= 0")


def _page(q, limit, offset):
    _check_page(limit, offset)
    return q.limit(limit).offset(offset)


def categories(session: Session) -> list[dict]:
    """Every category a real source provides, with its source and how many assets have been seen."""
    counts = dict(session.execute(select(Asset.category, func.count()).group_by(Asset.category)).all())
    return [dict(category=c, source=s, assets=counts.get(c, 0)) for c, s in CATEGORY_SOURCE.items()]


def _sources(session):
    return {s.id: s for s in session.scalars(select(DataSource))}


def _price_row(p, a, src, now):
    return dict(asset_id=a.id, icon=a.icon_url, name=a.name, category=a.category, ts=p.ts, value=p.value,
                reference_currency=p.reference_currency, volume=p.volume, listing_count=p.listing_count,
                source=src.name, status=read_status(p.quality_status, p.ts, src, now))


def _prices(league_id, asset_id=None, category=None, since=None):
    q = league_select(PriceHistory, league_id).join(Asset, Asset.id == PriceHistory.asset_id).add_columns(Asset)
    if asset_id is not None:
        q = q.where(PriceHistory.asset_id == asset_id)
    if category is not None:
        q = q.where(Asset.category == category)
    if since is not None:
        q = q.where(PriceHistory.ts >= since)
    return q


def price_history(session: Session, league_id: int, asset_id: int | None = None, category: str | None = None,
                  since: datetime | None = None, limit: int = 100, offset: int = 0,
                  now: datetime | None = None) -> list[dict]:
    """Price observations in one league, newest first, paginated."""
    now, src = now or datetime.now(UTC), _sources(session)
    q = _page(_prices(league_id, asset_id, category, since)
              .order_by(PriceHistory.ts.desc(), PriceHistory.id.desc()), limit, offset)
    return [_price_row(p, a, src[p.source_id], now) for p, a in session.execute(q)]


def market_snapshot(session: Session, league_id: int, category: str | None = None, limit: int = 100,
                    offset: int = 0, now: datetime | None = None) -> list[dict]:
    """Latest observation of every asset in one league, by category and name, paginated."""
    now, src = now or datetime.now(UTC), _sources(session)
    latest = (league_select(PriceHistory, league_id)
              .with_only_columns(PriceHistory.asset_id, func.max(PriceHistory.ts).label("ts"))
              .group_by(PriceHistory.asset_id).subquery())
    q = (_prices(league_id, category=category)
         .join(latest, and_(latest.c.asset_id == PriceHistory.asset_id, latest.c.ts == PriceHistory.ts))
         .order_by(Asset.category, Asset.name, PriceHistory.id))
    return [_price_row(p, a, src[p.source_id], now) for p, a in session.execute(_page(q, limit, offset))]


def currency_analysis(session: Session, league_id: int, hours: int = 24, limit: int = 100, offset: int = 0,
                      now: datetime | None = None) -> list[dict]:
    """CX pairs in one league over the `hours` before the newest CX hour: latest low/high ratio, median hourly
    mid and median hourly spread % ((high-low)/low) over the window, so one thin or junk hour cannot set the
    price; summed volume (in base). Sorted by volume. The window ends at the newest data,
    not at `now`, so old data is still shown — labelled STALE."""
    _check_page(limit, offset)
    now = now or datetime.now(UTC)
    newest = session.scalar(league_select(CurrencyRate, league_id).with_only_columns(func.max(CurrencyRate.ts)))
    if newest is None:
        return []
    src, names = get_source(session, "cx_history"), dict(session.execute(
        select(Asset.id, Asset.name).where(Asset.category == "cx")).all())
    rows = session.scalars(league_select(CurrencyRate, league_id)
                           .where(CurrencyRate.ts > newest - timedelta(hours=hours)).order_by(CurrencyRate.ts))
    pairs = defaultdict(list)
    for r in rows:
        pairs[r.base_asset_id, r.quote_asset_id].append(r)
    out = []
    for (base, quote), rs in pairs.items():
        priced = [r for r in rs if r.ratio_low is not None and r.ratio_high is not None]
        last = priced[-1] if priced else rs[-1]
        spreads = [(r.ratio_high - r.ratio_low) / r.ratio_low * 100 for r in priced if r.ratio_low]
        out.append(dict(base=names.get(base), quote=names.get(quote), base_asset_id=base, quote_asset_id=quote,
                        ts=last.ts, ratio_low=last.ratio_low, ratio_high=last.ratio_high,
                        mid=median((r.ratio_low + r.ratio_high) / 2 for r in priced) if priced else None,
                        spread_pct=round(median(spreads), 4) if spreads else None,
                        volume=sum(r.volume or 0 for r in rs), hours=hours,
                        status=read_status(last.quality_status, last.ts, src, now)))
    out.sort(key=lambda d: (-d["volume"], d["base"] or "", d["quote"] or ""))
    # ponytail: paginates after aggregating in Python; fine for ~hundreds of pairs per league, SQL GROUP BY if more
    return out[offset:offset + limit]


def _series_by_asset(session, league_id, category, since, names=None):
    src, q = _sources(session), _prices(league_id, category=category, since=since)
    if names is not None:
        q = q.where(Asset.name.in_(names))
    by_asset = defaultdict(list)
    for p, a in session.execute(q.order_by(PriceHistory.asset_id, PriceHistory.ts)):
        by_asset[a].append((p, src[p.source_id]))
    return by_asset


def market_board(session: Session, league_id: int, category: str, days: int = 7,
                 now: datetime | None = None) -> list[dict]:
    """Every asset priced in one category in the last `days`: latest price, its series and % change, priciest first."""
    now, out = now or datetime.now(UTC), []
    for a, obs in _series_by_asset(session, league_id, category, now - timedelta(days=days)).items():
        (last, src), first = obs[-1], obs[0][0].value
        out.append(dict(asset_id=a.id, icon=a.icon_url, name=a.name, value=last.value,
                        reference_currency=last.reference_currency, volume=last.volume,
                        listing_count=last.listing_count, spark=[p.value for p, _ in obs],
                        forecast=analytics.predict([(p.ts, p.value) for p, _ in obs], 24),
                        change=(last.value - first) / first * 100 if len(obs) > 1 and first else None,
                        status=read_status(last.quality_status, last.ts, src, now)))
    return sorted(out, key=lambda r: -r["value"])


def _freshness(session, cache, obs, league_id, now):
    """Worse of the source's last success (per league) and the newest point's own age."""
    last, src = obs[-1]
    if src.name not in cache:
        cache[src.name] = source_freshness(session, src.name, league_id, now)
    if read_status(last.quality_status, last.ts, src, now) == STALE and cache[src.name] == FRESH:
        return STALE
    return cache[src.name]


def scan(session: Session, league_id: int, category: str | None = None, hours: int = 48, limit: int = 50,
         offset: int = 0, now: datetime | None = None) -> list[dict]:
    """Opportunity Score for every asset priced in one league in the last `hours`, best first, paginated.

    Freshness is the worse of the source's last success (per league) and the asset's own newest point.
    """
    _check_page(limit, offset)
    now = now or datetime.now(UTC)
    cache, out = {}, []
    for a, obs in _series_by_asset(session, league_id, category, now - timedelta(hours=hours)).items():
        last, _ = obs[-1]
        freshness = _freshness(session, cache, obs, league_id, now)
        s = analytics.opportunity_score([(p.ts, p.value) for p, _ in obs], last.volume, freshness,
                                        estimated_input=any(p.quality_status in _LOW_QUALITY for p, _ in obs),
                                        listings=last.listing_count)
        out.append(dict(asset_id=a.id, icon=a.icon_url, name=a.name, category=a.category, value=last.value,
                        reference_currency=last.reference_currency, ts=last.ts, **s))
    out.sort(key=lambda d: (-d["score"], -d["confidence"], d["name"], d["asset_id"]))
    return out[offset:offset + limit]


def forecast(session: Session, league_id: int, asset_id: int, horizon_h: float = 24, hours: int = 48,
             now: datetime | None = None) -> dict | None:
    """ESTIMATED price `horizon_h` hours after the asset's newest point in one league, or None if too little data."""
    now = now or datetime.now(UTC)
    rows = session.execute(_prices(league_id, asset_id=asset_id, since=now - timedelta(hours=hours))
                           .order_by(PriceHistory.ts)).all()
    return analytics.predict([(p.ts, p.value) for p, _ in rows], horizon_h)
