import logging
import sqlite3
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from poe2_lightning import config
from poe2_lightning.db import backup_db, make_engine, make_session
from poe2_lightning.models import (
    Asset,
    Base,
    CurrencyRate,
    DataSource,
    League,
    MarketSnapshot,
    PriceHistory,
    QualityStatus,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
TABLES = {"leagues", "data_sources", "source_status", "assets", "price_history", "currency_rates", "market_snapshots",
          "portfolio", "portfolio_balances", "transactions", "paper_trading_sessions", "simulated_transactions",
          "watchlist", "alerts", "heartbeat", "saved_builds"}


@pytest.fixture(autouse=True)
def _isolated_dirs(tmp_path, monkeypatch):
    for name in ("data_dir", "log_dir", "backup_dir"):
        monkeypatch.setattr(config.settings, name, tmp_path / name)


@pytest.fixture
def session(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    Base.metadata.create_all(engine)
    with make_session(engine)() as s:
        s.add_all([
            League(id=1, name="Standard", first_seen=NOW, last_seen=NOW),
            DataSource(id=1, name="poe.ninja", kind="aggregator", base_url="https://poe.ninja", freshness_threshold_s=3600),
            Asset(id=1, source_key="divine", name="Divine Orb", category="currency"),
            Asset(id=2, source_key="exalted", name="Exalted Orb", category="currency"),
        ])
        s.commit()
        yield s


def price(**kw):
    row = dict(league_id=1, asset_id=1, ts=NOW, value=1.0, reference_currency="exalted", source_id=1,
               quality_status=QualityStatus.AGGREGATED)
    return PriceHistory(**(row | kw))


def assert_rejected(s, *rows):
    s.add_all(rows)
    with pytest.raises(IntegrityError):
        s.commit()
    s.rollback()


def test_defaults_and_user_agent_has_no_contact_info():
    s = config.Settings(_env_file=None)
    assert s.db_url.startswith("sqlite:///") and s.backup_keep == 7
    assert "@" not in config.USER_AGENT and config.USER_AGENT.startswith("poe2-lightning/")


def test_sqlite_pragmas(session):
    conn = session.connection()
    assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
    assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


def test_duplicate_price_rejected(session):
    session.add(price()); session.commit()
    assert_rejected(session, price(value=2.0))


def test_duplicate_currency_rate_rejected(session):
    rate = dict(league_id=1, ts=NOW, base_asset_id=1, quote_asset_id=2, source_id=1, quality_status="AGGREGATED")
    session.add(CurrencyRate(**rate)); session.commit()
    assert_rejected(session, CurrencyRate(**rate))


def test_duplicate_snapshot_hash_rejected(session):
    snap = dict(league_id=1, ts=NOW, source_id=1, record_count=3, raw_hash="a" * 64)
    session.add(MarketSnapshot(**snap)); session.commit()
    assert_rejected(session, MarketSnapshot(**snap))


def test_league_id_required(session):
    assert_rejected(session, price(league_id=None))


def test_foreign_key_enforced(session):
    assert_rejected(session, price(league_id=999))


def test_quality_status_check_constraint(session):
    session.add(price())
    session.flush()
    with pytest.raises(IntegrityError):
        session.connection().exec_driver_sql("UPDATE price_history SET quality_status='REAL'")
    session.rollback()


def test_alembic_upgrade_creates_schema_and_backs_up(tmp_path):
    db = tmp_path / "m.db"
    cfg = Config("alembic.ini")
    cfg.attributes["url"] = f"sqlite:///{db.as_posix()}"
    command.upgrade(cfg, "head")
    assert TABLES <= set(inspect(make_engine(cfg.attributes["url"])).get_table_names())
    assert not (tmp_path / "backup_dir").exists()  # nothing to back up on first run
    command.upgrade(cfg, "head")
    assert len(list((tmp_path / "backup_dir").glob("m-*.db"))) == 1


def test_backup_integrity_and_retention(tmp_path):
    db = tmp_path / "b.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE x (v)"); c.execute("INSERT INTO x VALUES (42)")
    for _ in range(4):
        dest = backup_db(db, keep=2)
    assert len(list((tmp_path / "backup_dir").glob("b-*.db"))) == 2
    with sqlite3.connect(dest) as c:
        assert c.execute("SELECT v FROM x").fetchone() == (42,)
    assert backup_db(tmp_path / "missing.db") is None


def test_logging_writes_to_log_dir(tmp_path):
    from poe2_lightning.log import setup_logging

    root = logging.getLogger()
    try:
        setup_logging("test").warning("hello")
        setup_logging("test")  # idempotent
        handlers = [h for h in root.handlers if isinstance(h, RotatingFileHandler)]
        assert len(handlers) == 1
        handlers[0].flush()
        assert "hello" in (tmp_path / "log_dir" / "test.log").read_text(encoding="utf-8")
    finally:
        for h in root.handlers[:]:
            if isinstance(h, (RotatingFileHandler, logging.StreamHandler)) and h.__class__.__module__.startswith("logging"):
                root.removeHandler(h); h.close()
