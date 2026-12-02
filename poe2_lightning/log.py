import logging
from logging.handlers import RotatingFileHandler

from poe2_lightning.config import settings


def setup_logging(component: str) -> logging.Logger:
    """Console + rotating file logs/<component>.log (5 x 2 MB). Idempotent (one file handler per process)."""
    root = logging.getLogger()
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        settings.log_dir.mkdir(parents=True, exist_ok=True)
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        for h in (
            logging.StreamHandler(),
            RotatingFileHandler(settings.log_dir / f"{component}.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"),
        ):
            h.setFormatter(fmt)
            root.addHandler(h)
        root.setLevel(settings.log_level)
    return logging.getLogger(f"poe2_lightning.{component}")
