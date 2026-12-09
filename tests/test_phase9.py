"""Phase 9 on temp DBs: alerts (dedupe, cooldown, delivery truth), worker lock/crash/restart, backup restore."""
import sqlite3
import urllib.error
from datetime import UTC, datetime, timedelta

import pytest
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select
from test_collectors import FakeClient, _isolated_dirs, league, session, status  # noqa: F401
from test_phase6 import CX, seed_cx, seed_ninja

from poe2_lightning import alerts, config, db, worker
from poe2_lightning.http import SourceError
from poe2_lightning.ingest import asset_ids
from poe2_lightning.models import Alert, AlertStatus, League

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def watched(s, value=1.5, **kw):
    lg = league(s).id
    seed_ninja(s, lg, "divine", value, ts=NOW - timedelta(minutes=10))
    aid = asset_ids(s, {"ninja:divine": ("divine", "Currency", None)})["ninja:divine"]
    return lg, alerts.set_watch(s, lg, aid, **{"above": 1.0, "below": None, **kw})


def all_alerts(s, lg):
    return s.scalars(select(Alert).where(Alert.league_id == lg)).all()


# --- alerts ---

def test_threshold_dedupe_and_cooldown(session):
    lg, w = watched(session, cooldown_s=3600)
    assert alerts.evaluate(session, lg, NOW) == 1
    assert alerts.evaluate(session, lg, NOW + timedelta(minutes=5)) == 0  # same condition inside cooldown
    assert alerts.evaluate(session, lg, NOW + timedelta(hours=2)) == 1    # cooldown over
    msg = all_alerts(session, lg)[0].message
    assert "divine" in msg and "above 1" in msg and "UTC" in msg


def test_threshold_not_crossed_and_other_league_untouched(session):
    lg, _ = watched(session, value=0.5)
    other = session.scalar(select(League.id).where(League.id != lg))
    assert alerts.evaluate(session, lg, NOW) == 0 and alerts.evaluate(session, other, NOW) == 0
    with pytest.raises(ValueError):
        alerts.set_watch(session, lg, 1, None, None)


def test_watch_on_cx_only_asset_uses_cx_rate(session):
    lg = league(session).id
    seed_cx(session, lg, 400, 420, ts=NOW - timedelta(minutes=10))  # 1 divine = 410 exalted on CX
    ex = asset_ids(session, {CX + "CurrencyAddModToRare": ("CurrencyAddModToRare", "cx", None)})[
        CX + "CurrencyAddModToRare"]
    alerts.set_watch(session, lg, ex, above=None, below=0.01)
    assert alerts.evaluate(session, lg, NOW) == 1
    msg = all_alerts(session, lg)[0].message
    assert "divine is below 0.01" in msg and msg.endswith("[FRESH, cx]")


def test_failed_delivery_is_never_reported_delivered(session):
    lg, _ = watched(session)
    alerts.evaluate(session, lg, NOW)

    def boom(url, content):
        raise urllib.error.URLError("unreachable https://discord.com/api/webhooks/SECRET")

    for i, send in enumerate([boom, lambda u, c: 500, boom, boom, boom]):
        assert alerts.deliver(session, lg, send=send, webhook="https://x/SECRET", now=NOW + timedelta(hours=i)) == 0
        a = all_alerts(session, lg)[0]
        assert a.status != AlertStatus.DELIVERED and a.delivered_at is None and a.attempts == i + 1
    assert a.status == AlertStatus.FAILED and "SECRET" not in a.last_error
    assert alerts.deliver(session, lg, send=lambda u, c: 204, webhook="https://x", now=NOW + timedelta(days=1)) == 0
    assert all_alerts(session, lg)[0].status == AlertStatus.FAILED


def test_retry_then_delivered_and_no_webhook_is_local(session):
    lg, _ = watched(session)
    alerts.evaluate(session, lg, NOW)
    sent = []
    assert alerts.deliver(session, lg, send=lambda u, c: 503, webhook="https://x", now=NOW) == 0
    ok = lambda u, c: sent.append(c) or 204
    assert alerts.deliver(session, lg, send=ok, webhook="https://x", now=NOW + timedelta(seconds=299)) == 0  # backoff
    assert alerts.deliver(session, lg, send=ok, webhook="https://x", now=NOW + timedelta(seconds=300)) == 1
    a = all_alerts(session, lg)[0]
    assert a.status == AlertStatus.DELIVERED and a.attempts == 2 and sent[0].startswith("[Runes of Aldur] P2")
    alerts.evaluate(session, lg, NOW + timedelta(hours=2))
    assert alerts.deliver(session, lg, webhook="", now=NOW) == 0
    assert {x.status for x in all_alerts(session, lg)} == {AlertStatus.DELIVERED, AlertStatus.LOCAL}
    assert [h["status"] for h in alerts.history(session, lg)] == ["local", "delivered"]


def test_retention_prunes_only_old_price_rows(session, caplog):
    from poe2_lightning.models import PriceHistory
    watched(session)  # one price row at NOW - 10 min
    keep = timedelta(days=config.settings.retention_days)
    worker.job_retention(session, None, NOW - timedelta(minutes=10) + keep)  # row ts == cutoff: kept
    assert session.query(PriceHistory).count() == 1
    worker.job_retention(session, None, NOW + keep)
    assert session.query(PriceHistory).count() == 0
    assert "VACUUM skipped" not in caplog.text  # VACUUM ran outside the session's transaction


def test_delete_watch_removes_its_alerts(session):
    lg, w = watched(session)
    alerts.evaluate(session, lg, NOW)
    alerts.delete_watch(session, lg, w.id)
    assert alerts.watches(session, lg) == [] and all_alerts(session, lg) == []


# --- worker: one instance, crash containment, restart recovery ---

def factory(s):
    return db.make_session(s.get_bind())


def test_second_worker_refused_until_stale_or_stopped(session):
    S = factory(session)
    assert worker.worker_state(session, NOW)["state"] == "NEVER_RAN"
    assert worker.acquire(S, pid=1, now=NOW)
    assert not worker.acquire(S, pid=2, now=NOW + timedelta(seconds=30))  # duplicate worker blocked
    assert worker.worker_state(session, NOW + timedelta(seconds=30))["state"] == "RUNNING"
    # pid 1 crashes (no more heartbeats): state goes STALE and a restart takes over
    later = NOW + worker.STALE_AFTER + timedelta(seconds=1)
    session.expire_all()
    assert worker.worker_state(session, later)["state"] == "STALE"
    assert worker.acquire(S, pid=2, now=later)
    worker.beat(S, now=later, stopped=True)
    session.expire_all()
    assert worker.worker_state(session, later)["state"] == "STOPPED"
    assert worker.acquire(S, pid=3, now=later)  # clean stop: next start is immediate


def test_job_crash_is_contained(session, monkeypatch):
    monkeypatch.setitem(worker.JOBS, "boom", (60, lambda s, c, n: 1 / 0))
    assert worker.run_job(factory(session), None, "boom", NOW) is False


def test_collector_outage_is_recorded_not_raised(session):
    client = FakeClient({"trade2/data/leagues": SourceError("HTTP 503", 503)})
    assert worker.run_job(factory(session), client, "leagues", NOW) is True
    assert status(session, "trade2_leagues").consecutive_failures == 1


def test_alerts_job_runs_for_active_leagues(session):
    lg, _ = watched(session)
    assert worker.run_job(factory(session), None, "alerts", NOW)
    assert [a.status for a in all_alerts(session, lg)] == [AlertStatus.LOCAL]  # no webhook in tests


def test_jobs_never_overlap_and_missed_runs_coalesce(session):
    sched = worker.build(BackgroundScheduler(timezone=UTC), factory(session), None)
    jobs = {j.id: j for j in sched.get_jobs()}
    assert set(jobs) == set(worker.JOBS) | {"heartbeat"}
    assert all(j.max_instances == 1 and j.coalesce for j in jobs.values())


# --- backup restore ---

def test_restore_round_trip_and_corrupt_backup_rejected(tmp_path):
    path = tmp_path / "live.db"
    with sqlite3.connect(path) as c:
        c.execute("create table t (v)")
        c.execute("insert into t values ('before')")
    c.close()
    backup = db.backup_db(path)
    with sqlite3.connect(path) as c:
        c.execute("update t set v = 'after'")
    c.close()
    previous = db.restore_db(backup, path)
    with sqlite3.connect(path) as c:
        assert c.execute("select v from t").fetchall() == [("before",)]
    c.close()
    with sqlite3.connect(previous) as c:  # the replaced DB was kept
        assert c.execute("select v from t").fetchall() == [("after",)]
    c.close()
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"SQLite format 3\x00" + b"\xff" * 4096)
    with pytest.raises((RuntimeError, sqlite3.DatabaseError)):
        db.restore_db(bad, path)
    with sqlite3.connect(path) as c:
        assert c.execute("select v from t").fetchall() == [("before",)]  # untouched
    c.close()
    assert config.settings.backup_dir == tmp_path / "backup_dir"


def test_build_budget_alert_needs_every_price_and_dedupes(session):
    from poe2_lightning import budget
    lg = league(session).id
    seed_ninja(session, lg, "exalted", 0.0025, ts=NOW - timedelta(minutes=10))  # 100 exalted = 0.25 divine
    item = {"name": "Doom Loop", "base": "Ring", "rarity": "RARE"}
    est = {str(lg): {"Doom Loop": {"price": 100, "currency": "exalted", "n": 3}}}
    b = budget.save(session, lg, "Spark", {"items": [item], "est": est}, budget=1)
    budget.save(session, lg, "Half", {"items": [item, {**item, "name": "Unpriced"}], "est": est}, budget=1)
    assert alerts.evaluate(session, lg, NOW) == 1                           # "Half" has an unpriced item: no alert
    assert alerts.evaluate(session, lg, NOW + timedelta(minutes=5)) == 0    # deduped
    [a] = all_alerts(session, lg)
    assert a.build_id == b.id and "Spark" in a.message and "0.25" in a.message and "1 items ESTIMATED" in a.message
    other = session.scalar(select(League.id).where(League.id != lg))
    assert alerts.evaluate(session, other, NOW) == 0
    budget.delete(session, lg, b.id)
    assert all_alerts(session, lg) == []                                    # FK cascade
