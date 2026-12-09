"""Shared ingestion: source catalog, source status monitoring, Data Quality Engine (freshness, duplicates)."""

import hashlib
import json
import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from poe2_lightning.http import SourceError
from poe2_lightning.models import Asset, DataSource, MarketSnapshot, SourceStatus

log = logging.getLogger("poe2_lightning.ingest")

# name -> (kind, base_url, freshness_threshold_s). Thresholds: 2x the expected update interval.
SOURCES = {
    "trade2_leagues": ("trade2", "https://www.pathofexile.com/api/trade2/data/leagues", 2 * 86400),
    "ninja_exchange": ("poe.ninja", "https://poe.ninja/poe2/api/economy/exchange/current/overview", 2 * 3600),
    "ninja_leagues": ("poe.ninja", "https://poe.ninja/poe2/api/data/index-state", 2 * 86400),
    "scout_unique": ("poe2scout", "https://api.poe2scout.com/poe2/Leagues/{league}/Uniques/ByCategory", 2 * 3600),
    "cx_history": ("ggg_cx", "https://web.poecdn.com/api/currency-exchange/poe2/", 3 * 3600),
}

FRESH, STALE, UNAVAILABLE = "FRESH", "STALE", "UNAVAILABLE"


def _utc(dt):
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt  # SQLite drops tzinfo


def get_source(session: Session, name: str) -> DataSource:
    src = session.scalar(select(DataSource).where(DataSource.name == name))
    if src is None:
        kind, url, threshold = SOURCES[name]
        src = DataSource(name=name, kind=kind, base_url=url, freshness_threshold_s=threshold)
        session.add(src)
        session.flush()
    return src


def _status_query(source_id, league_id):
    return select(SourceStatus).where(SourceStatus.source_id == source_id,
                                      SourceStatus.league_id.is_(None) if league_id is None
                                      else SourceStatus.league_id == league_id)


def _status(session, source_id, league_id):
    st = session.scalar(_status_query(source_id, league_id))
    if st is None:
        st = SourceStatus(source_id=source_id, league_id=league_id, consecutive_failures=0)
        session.add(st)
    return st


def run(session: Session, source_name: str, league_id: int | None, fetch, ingest, now: datetime | None = None):
    """fetch() -> payload; ingest(source, payload) -> result. Any source/validation failure is recorded, not raised.

    Returns ingest's result, or None on failure. Commits.
    """
    now = now or datetime.now(UTC)
    src = get_source(session, source_name)
    try:
        result = ingest(src, fetch())
        err = None
    except (SourceError, ValueError) as e:  # pydantic ValidationError is a ValueError
        session.rollback()
        src, result, err = get_source(session, source_name), None, e
        log.warning("%s league=%s failed: %s", source_name, league_id, e)
    st = _status(session, src.id, league_id)
    st.last_attempt = now
    if err is None:
        st.last_success, st.consecutive_failures, st.last_error, st.rate_limited_until = now, 0, None, None
    else:
        st.consecutive_failures += 1
        st.last_error = f"{type(err).__name__}: {err}"[:500]
        retry_at = getattr(err, "retry_at", None)
        st.rate_limited_until = datetime.fromtimestamp(retry_at, UTC) if retry_at else None
    session.commit()
    return result


def source_freshness(session: Session, source_name: str, league_id: int | None = None,
                     now: datetime | None = None) -> str:
    """FRESH / STALE / UNAVAILABLE from the last successful collection (computed at read time, never stored)."""
    now = now or datetime.now(UTC)
    src = get_source(session, source_name)
    st = session.scalar(_status_query(src.id, league_id))  # read-only: never creates a status row
    if st is None or st.last_success is None:
        return UNAVAILABLE
    return STALE if (now - _utc(st.last_success)).total_seconds() > src.freshness_threshold_s else FRESH


def read_status(quality_status: str, ts: datetime, source: DataSource, now: datetime | None = None) -> str:
    """How an observation reads now: its stored status, or STALE once older than the source threshold."""
    now = now or datetime.now(UTC)
    return STALE if (now - _utc(ts)).total_seconds() > source.freshness_threshold_s else str(quality_status)


def new_snapshot(session: Session, source: DataSource, league_id: int, ts: datetime, payload, record_count: int,
                 extra: dict | None = None) -> bool:
    """Record one collection run. False if this exact payload was already ingested (duplicate -> skip rows)."""
    raw_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    if session.scalar(select(MarketSnapshot.id).where(MarketSnapshot.league_id == league_id,
                                                      MarketSnapshot.source_id == source.id,
                                                      MarketSnapshot.raw_hash == raw_hash)):
        log.info("%s league=%s: duplicate payload, skipped", source.name, league_id)
        return False
    session.add(MarketSnapshot(league_id=league_id, ts=ts, source_id=source.id, record_count=record_count,
                               raw_hash=raw_hash, extra=extra))
    return True


def asset_ids(session: Session, assets: dict[str, tuple[str, str, str | None]]) -> dict[str, int]:
    """Upsert {source_key: (name, category, details_id)} -> {source_key: id}."""
    if assets:
        session.execute(insert(Asset).values(
            [dict(source_key=k, name=n, category=c, details_id=d) for k, (n, c, d) in assets.items()]
        ).on_conflict_do_nothing())
    return dict(session.execute(select(Asset.source_key, Asset.id).where(Asset.source_key.in_(assets))).all())


def insert_rows(session: Session, model, rows: list[dict]) -> int:
    """INSERT, skipping rows that hit a UNIQUE constraint (re-collected observation). Returns rows inserted."""
    if not rows:
        return 0
    return session.execute(insert(model).values(rows).on_conflict_do_nothing()).rowcount
