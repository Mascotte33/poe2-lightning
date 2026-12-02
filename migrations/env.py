from logging.config import fileConfig
from pathlib import Path

from alembic import context

from poe2_lightning.db import backup_db, make_engine
from poe2_lightning.models import Base

if context.config.config_file_name:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

url = context.config.attributes.get("url") or context.config.get_main_option("sqlalchemy.url")
engine = make_engine(url)

# Back up an existing DB file before any migration touches it.
if engine.url.database and engine.url.database != ":memory:":
    backup_db(Path(engine.url.database))

with engine.connect() as conn:
    context.configure(connection=conn, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
