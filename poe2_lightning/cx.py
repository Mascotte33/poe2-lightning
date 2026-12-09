"""GGG Currency Exchange hourly history -> CurrencyRate (HISTORICAL), all registered leagues per request."""

import logging
from collections import defaultdict
from datetime import UTC, datetime

from pydantic import BaseModel
from sqlalchemy import select

from poe2_lightning.config import settings
from poe2_lightning.http import SourceError
from poe2_lightning.ingest import SOURCES, _utc, asset_ids, get_source, insert_rows, new_snapshot, run
from poe2_lightning.models import CurrencyRate, League, QualityStatus

log = logging.getLogger("poe2_lightning.cx")

# The current hour answers 404 and the CDN caches that 404 for ~a year, so only ask for hours that ended
# at least GRACE_S ago (KNOWN_ISSUES).
GRACE_S = 600


class _Market(BaseModel):
    league: str
    market_pair: tuple[str, str]
    volume_traded: dict[str, float]
    lowest_stock: dict[str, float]
    highest_stock: dict[str, float]
    lowest_ratio: dict[str, float]
    highest_ratio: dict[str, float]


class _Hour(BaseModel):
    next_change_id: int
    markets: list[_Market]


def last_complete_hour(now: datetime) -> int:
    """Epoch start of the newest hour that is safe to request."""
    return (int(now.timestamp()) - 3600 - GRACE_S) // 3600 * 3600


def _ratio(r, base, quote):
    """Quote per 1 base; None for markets with no trades (ratios are 0)."""
    return r[quote] / r[base] if r.get(base) and quote in r else None


def collect_hour(session, client, hour: int, now: datetime | None = None) -> tuple[int, int] | None:
    """Ingest one completed hour. Returns (rows inserted, markets skipped for unregistered leagues), None on failure."""
    now = now or datetime.now(UTC)
    if hour % 3600 or hour > last_complete_hour(now):
        raise ValueError(f"hour {hour} is not a completed hour boundary")  # caller bug, never fetched
    ts = datetime.fromtimestamp(hour, UTC)

    def ingest(src, payload):
        data = _Hour.model_validate(payload)
        if not data.markets:
            raise SourceError(f"cx_history: no markets for hour {hour}")
        leagues = {lg.name: lg.id for lg in session.scalars(select(League))}
        for name in {m.league for m in data.markets} & settings.private_league_names - leagues.keys():
            lg = League(name=name, realm="poe2", is_hardcore=name.startswith("HC "), is_private=True,
                        first_seen=ts, last_seen=ts)  # POE2L_PRIVATE_LEAGUES: tracked from CX data only
            session.add(lg)
            session.flush()
            leagues[name] = lg.id
        by_league, skipped = defaultdict(list), 0
        for raw, m in zip(payload["markets"], data.markets):
            if m.league in leagues:
                by_league[leagues[m.league]].append((raw, m))
            else:
                skipped += 1  # unknown leagues (private ones unless listed in POE2L_PRIVATE_LEAGUES) are not tracked
        ids = asset_ids(session, {f"cx:{k}": (k.rsplit("/", 1)[-1], "cx", None)
                                  for ms in by_league.values() for _, m in ms for k in m.market_pair})
        rows = []
        for league_id, ms in by_league.items():
            if not new_snapshot(session, src, league_id, ts, [raw for raw, _ in ms], len(ms)):
                continue
            for _, m in ms:
                base, quote = m.market_pair
                ratios = [r for r in (_ratio(m.lowest_ratio, base, quote), _ratio(m.highest_ratio, base, quote))
                          if r is not None]
                rows.append(dict(league_id=league_id, ts=ts, base_asset_id=ids[f"cx:{base}"],
                                 quote_asset_id=ids[f"cx:{quote}"], ratio_low=min(ratios, default=None),
                                 ratio_high=max(ratios, default=None), volume=m.volume_traded.get(base),
                                 stock_low=m.lowest_stock.get(base), stock_high=m.highest_stock.get(base),
                                 source_id=src.id, quality_status=QualityStatus.HISTORICAL))
        return insert_rows(session, CurrencyRate, rows), skipped

    return run(session, "cx_history", None, lambda: client.get_json(SOURCES["cx_history"][1] + str(hour)), ingest, now)


def backfill(session, client, days: int = 30, now: datetime | None = None) -> int:
    """Fetch every completed hour of the last `days` days not yet stored (D-005). Returns hours ingested."""
    now = now or datetime.now(UTC)
    last = last_complete_hour(now)
    src = get_source(session, "cx_history")
    have = {int(_utc(t).timestamp()) for t in
            session.scalars(select(CurrencyRate.ts).where(CurrencyRate.source_id == src.id).distinct())}
    # ponytail: an hour with no rows for registered leagues is re-fetched each run; track fetched hours if that bites.
    done = 0
    for hour in range(last - days * 86400 + 3600, last + 1, 3600):
        if hour not in have and collect_hour(session, client, hour, now) is not None:
            done += 1
    log.info("cx backfill: %d hours ingested", done)
    return done
