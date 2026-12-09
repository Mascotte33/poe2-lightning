"""Phase 10 end to end on a fixture DB: alembic head -> worker jobs with a fake client -> every dashboard page.

No live calls: the fake client serves recorded fixtures for one league and 404s everything else.
"""
from alembic import command
from alembic.config import Config
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func, select
from streamlit.testing.v1 import AppTest
from test_collectors import HOUR, NOW, FakeClient, _isolated_dirs, fixture  # noqa: F401
from test_dashboard import APP

from poe2_lightning import alerts, db, worker
from poe2_lightning.config import settings
from poe2_lightning.dashboard import PAGES
from poe2_lightning.leagues import default_league
from poe2_lightning.models import Alert, AlertStatus, CurrencyRate, League, PriceHistory, SourceStatus

LEAGUE = "league=Runes+of+Aldur&"  # the only league the fake poe.ninja knows


def test_worker_then_dashboard_on_migrated_db():
    cfg = Config("alembic.ini")
    cfg.attributes["url"] = settings.db_url
    command.upgrade(cfg, "head")
    Session = db.make_session(db.make_engine(settings.db_url))
    client = FakeClient({"trade2/data/leagues": fixture("trade2_leagues.json"),
                         LEAGUE + "type=Currency": fixture("ninja_exchange_currency.json"),
                         "Leagues/Runes%20of%20Aldur/Uniques/ByCategory?category=sanctum": fixture("scout_uniques_sanctum.json"),
                         str(HOUR): fixture("cx_hour.json")})

    # the scheduler the worker would start, then each job once in first-run order
    assert {j.id for j in worker.build(BackgroundScheduler(timezone="UTC"), Session, client).get_jobs()} \
        == set(worker.JOBS) | {"heartbeat"}
    assert worker.acquire(Session, pid=1, now=NOW)
    for name in ("leagues", "ninja", "cx"):
        assert worker.run_job(Session, client, name, NOW)
    with Session() as s:
        lg = s.scalar(select(League.id).where(League.name == "Runes of Aldur"))
        dflt = default_league(s).id
        aid = s.scalar(select(PriceHistory.asset_id).where(PriceHistory.league_id == lg))
        alerts.set_watch(s, lg, aid, above=1e-9, below=None)
    for name in ("alerts", "backup"):
        assert worker.run_job(Session, client, name, NOW)
    worker.beat(Session, now=NOW, stopped=True)

    with Session() as s:
        # league separation: poe.ninja rows only for the league the source answered for
        assert set(s.scalars(select(PriceHistory.league_id).distinct())) == {lg}
        assert s.scalar(select(func.count()).select_from(CurrencyRate).where(CurrencyRate.league_id == lg))
        # sources: the 404s (other types, other hours) were recorded as failures, nothing raised
        assert s.scalar(select(func.count()).select_from(SourceStatus).where(SourceStatus.consecutive_failures > 0))
        assert [a.status for a in s.scalars(select(Alert))] == [AlertStatus.LOCAL]
        assert worker.worker_state(s, NOW)["state"] == "STOPPED"
    assert len(list(settings.backup_dir.glob("*.db"))) == 1

    for page in PAGES:
        at = AppTest.from_file(APP, default_timeout=60).run()
        at.segmented_control(key="nav").set_value(page).run()
        assert not at.exception, (page, [e.message for e in at.exception])
        assert at.selectbox(key="league").value == dflt
