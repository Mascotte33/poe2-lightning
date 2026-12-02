import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from poe2_lightning.config import settings


def make_engine(url: str | None = None) -> Engine:
    url = url or settings.db_url
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")  # worker writes while dashboard reads
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    return engine


def make_session(engine: Engine):
    return sessionmaker(engine, expire_on_commit=False)


def backup_db(db_path: Path, backup_dir: Path | None = None, keep: int | None = None) -> Path | None:
    """Consistent online copy via the sqlite backup API, verified with integrity_check. Keeps newest `keep`."""
    if not db_path.exists():
        return None
    backup_dir = backup_dir or settings.backup_dir
    keep = keep or settings.backup_keep
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / f"{db_path.stem}-{datetime.now(UTC):%Y%m%dT%H%M%S%f}.db"
    with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(dest)) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(f"backup failed integrity check: {dest}")
    for old in sorted(backup_dir.glob(f"{db_path.stem}-*.db"))[:-keep]:
        old.unlink()
    return dest
