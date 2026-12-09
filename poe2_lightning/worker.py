"""Background worker: runs the existing collectors, alerts and backups on a schedule.

Run: python -m poe2_lightning.worker (start_worker.bat restarts it after a crash).
One worker per DB: a fresh heartbeat from another process blocks start (exit 3); a stale one is taken over.
Jobs never overlap (max_instances=1) and missed runs collapse into one (coalesce). A job that raises is logged;
the worker keeps running.
"""
import logging
import os
import signal
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError

from poe2_lightning import alerts, cx, db, market, ninja, scout
from poe2_lightning.config import settings
from poe2_lightning.http import Client
from poe2_lightning.ingest import _utc
from poe2_lightning.leagues import fetch_leagues, fetch_past_leagues
from poe2_lightning.log import setup_logging
from poe2_lightning.models import (CurrencyRate, Heartbeat, League, LeagueStatus, MarketSnapshot, OpportunityScore,
                                   PriceHistory)

COMPONENT = "worker"
HEARTBEAT_S = 60
STALE_AFTER = timedelta(seconds=3 * HEARTBEAT_S)
log = logging.getLogger(f"poe2_lightning.{COMPONENT}")


def _active(s):
    return s.scalars(select(League).where(League.status == LeagueStatus.ACTIVE, ~League.is_private)).all()


def job_leagues(s, client, now):
    fetch_leagues(s, client, now)


def job_ninja(s, client, now):
    # past leagues' prices are frozen: collect each once, until it has any price rows
    past = fetch_past_leagues(s, client, now) or []
    todo = _active(s) + [lg for lg in s.scalars(select(League).where(League.name.in_(past), League.status == LeagueStatus.ENDED))
                         if s.scalar(select(PriceHistory.id).where(PriceHistory.league_id == lg.id).limit(1)) is None]
    for lg in todo:
        for t in ninja.EXCHANGE_TYPES:
            ninja.collect_exchange(s, client, lg, t, now)
        for c in scout.UNIQUE_TYPES:
            scout.collect_unique(s, client, lg, c, now)


def job_cx(s, client, now):
    cx.backfill(s, client, now=now)


def job_alerts(s, client, now):
    for lg in _active(s):
        alerts.evaluate(s, lg.id, now)
        alerts.deliver(s, lg.id, now=now)


def job_scores(s, client, now):
    """Store each active league's Opportunity Scores so the Scanner can chart them over time."""
    for lg in _active(s):
        s.add_all(OpportunityScore(league_id=lg.id, asset_id=r["asset_id"], ts=_utc(now), score=r["score"],
                                   confidence=r["confidence"]) for r in market.scan(s, lg.id, limit=market.MAX_PAGE, now=now))
    s.commit()


def job_backup(s, client, now):
    db.backup_db(Path(settings.db_url.removeprefix("sqlite:///")))


def job_retention(s, client, now):
    """Delete price rows older than settings.retention_days, then VACUUM so the file shrinks (skipped if busy)."""
    if settings.retention_days <= 0:
        return
    cutoff = _utc(now) - timedelta(days=settings.retention_days)
    for m in (PriceHistory, CurrencyRate, MarketSnapshot, OpportunityScore):
        n = s.execute(delete(m).where(m.ts < cutoff)).rowcount
        log.info("retention: %d %s rows before %s", n, m.__tablename__, cutoff)
    s.commit()
    try:  # VACUUM cannot run inside a transaction; a dashboard read can make it busy -> retry next day
        with s.get_bind().connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.exec_driver_sql("VACUUM")
    except OperationalError as e:
        log.warning("retention: VACUUM skipped (%s)", e)


# name -> (interval seconds, job). Order = first-run order: leagues before collectors that need them.
JOBS = {"leagues": (6 * 3600, job_leagues), "ninja": (3600, job_ninja), "cx": (3600, job_cx),
        "alerts": (300, job_alerts), "scores": (3600, job_scores), "backup": (86400, job_backup),
        "retention": (86400, job_retention)}


def run_job(Session, client, name, now=None):
    """One job in its own session. Exceptions are logged, never propagated (the scheduler stays up)."""
    try:
        with Session() as s:
            JOBS[name][1](s, client, now or datetime.now(UTC))
        return True
    except Exception:  # noqa: BLE001
        log.exception("job %s crashed", name)
        return False


def acquire(Session, pid=None, now=None):
    """Claim the heartbeat row. False if another live worker holds it."""
    pid, now = pid or os.getpid(), now or datetime.now(UTC)
    with Session() as s:
        hb = s.get(Heartbeat, COMPONENT)
        if hb and hb.pid != pid and hb.stopped_at is None and now - _utc(hb.beat_at) < STALE_AFTER:
            return False
        if hb and hb.stopped_at is None:
            log.warning("previous worker pid %s did not stop cleanly; taking over", hb.pid)
        s.merge(Heartbeat(component=COMPONENT, pid=pid, started_at=now, beat_at=now, stopped_at=None))
        s.commit()
    return True


def beat(Session, now=None, stopped=False):
    now = now or datetime.now(UTC)
    with Session() as s:
        hb = s.get(Heartbeat, COMPONENT)
        hb.beat_at = now
        if stopped:
            hb.stopped_at = now
        s.commit()


def worker_state(session, now=None) -> dict:
    """RUNNING / STALE (no beat lately: crashed or hung) / STOPPED / NEVER_RAN, for the System Health page."""
    now, hb = now or datetime.now(UTC), session.get(Heartbeat, COMPONENT)
    if hb is None:
        return dict(state="NEVER_RAN")
    state = "STOPPED" if hb.stopped_at else "RUNNING" if now - _utc(hb.beat_at) < STALE_AFTER else "STALE"
    return dict(state=state, pid=hb.pid, started_at=hb.started_at, last_beat=hb.beat_at, stopped_at=hb.stopped_at)


def build(sched, Session, client):
    """Add every job: no overlap, missed runs coalesced, first run now (catch-up after a restart)."""
    now = datetime.now(UTC)
    for i, (name, (secs, _)) in enumerate(JOBS.items()):
        sched.add_job(run_job, "interval", args=(Session, client, name), id=name, seconds=secs, max_instances=1,
                      coalesce=True, misfire_grace_time=None, next_run_time=now + timedelta(seconds=i))
    sched.add_job(beat, "interval", args=(Session,), id="heartbeat", seconds=HEARTBEAT_S, executor="heartbeat",
                  max_instances=1, coalesce=True)
    return sched


def _stop(*_):
    raise SystemExit(0)


def main() -> int:
    setup_logging(COMPONENT)
    Session = db.make_session(db.make_engine())
    if not acquire(Session):
        log.error("another worker is running (fresh heartbeat); exiting")
        return 3
    # Collectors share one thread (one HTTP client, polite rate limits); the heartbeat has its own.
    sched = BlockingScheduler(timezone=UTC, executors={"default": ThreadPoolExecutor(1),
                                                       "heartbeat": ThreadPoolExecutor(1)})
    build(sched, Session, Client())
    for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", None)):
        if sig:
            signal.signal(sig, _stop)
    log.info("worker started pid=%s", os.getpid())
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        if sched.running:
            sched.shutdown(wait=True)  # let the running job finish
        beat(Session, stopped=True)
        log.info("worker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
