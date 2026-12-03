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


def restore_db(backup: Path, db_path: Path) -> Path | None:
    """Replace db_path with a verified backup. The current DB is backed up first (returned). Stop the worker first."""
    mem = sqlite3.connect(":memory:")  # held in memory: retention below may delete `backup` itself
    with closing(mem), closing(sqlite3.connect(f"file:{backup.as_posix()}?mode=ro", uri=True)) as src:
        if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(f"backup failed integrity check: {backup}")
        src.backup(mem)
        src.close()
        previous = backup_db(db_path)
        with closing(sqlite3.connect(db_path)) as dst:
            mem.backup(dst)
    return previous


if __name__ == "__main__":  # python -m poe2_lightning.db restore <backup.db>   (stop the worker and dashboard first)
    import sys

    if len(sys.argv) != 3 or sys.argv[1] != "restore":
        sys.exit("usage: python -m poe2_lightning.db restore <backup.db>")
    db_file = Path(settings.db_url.removeprefix("sqlite:///"))
    print(f"restored {sys.argv[2]} -> {db_file}; previous DB saved as {restore_db(Path(sys.argv[2]), db_file)}")
