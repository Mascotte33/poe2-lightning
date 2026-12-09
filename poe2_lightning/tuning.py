"""Editable analytics thresholds: overrides in data_dir/thresholds.json on top of the code defaults.

Only the dashboard reads these constants, so it calls load() on each run. Source freshness thresholds live in the
DB (data_sources.freshness_threshold_s) and are shared with the worker; set_freshness() edits those.
"""
import json

from sqlalchemy import select

from poe2_lightning import analytics, paper, signals
from poe2_lightning.config import settings
from poe2_lightning.models import DataSource

# name -> (namespace, key). Values are read at call time from these dicts / module globals.
TARGETS = {
    "arbitrage WIDE_SPREAD_PCT": (vars(signals), "WIDE_SPREAD_PCT"),
    "arbitrage LOW_VOLUME": (vars(signals), "LOW_VOLUME"),
    "paper SPREAD_PCT (ESTIMATED)": (vars(paper), "SPREAD_PCT"),
    "paper SLIPPAGE_PCT (ESTIMATED)": (vars(paper), "SLIPPAGE_PCT"),
    "score LIQUID_VOLUME": (vars(analytics), "LIQUID_VOLUME"),
    "score LIQUID_LISTINGS": (vars(analytics), "LIQUID_LISTINGS"),
    **{f"score freshness factor {k}": (analytics.FRESHNESS_FACTOR, k) for k in analytics.FRESHNESS_FACTOR},
}
DEFAULTS = {n: float(d[k]) for n, (d, k) in TARGETS.items()}


def _file():
    return settings.data_dir / "thresholds.json"


def load() -> dict:
    """Reset every target to its default, then apply the saved overrides. Returns the current values."""
    saved = json.loads(_file().read_text(encoding="utf-8")) if _file().exists() else {}
    for n, (d, k) in TARGETS.items():
        d[k] = float(saved.get(n, DEFAULTS[n]))
    return {n: d[k] for n, (d, k) in TARGETS.items()}


def save(values: dict) -> dict:
    """Persist values that differ from the defaults (unknown names and negatives are rejected)."""
    if bad := [n for n, v in values.items() if n not in TARGETS or float(v) < 0]:
        raise ValueError(f"invalid thresholds: {bad}")
    over = {n: float(v) for n, v in values.items() if float(v) != DEFAULTS[n]}
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(over, indent=1), encoding="utf-8")
    return load()


def freshness(session) -> dict:
    return {s.name: s.freshness_threshold_s for s in session.scalars(select(DataSource).order_by(DataSource.name))}


def set_freshness(session, values: dict) -> None:
    if bad := [n for n, v in values.items() if int(v) <= 0]:
        raise ValueError(f"freshness thresholds must be positive: {bad}")
    for src in session.scalars(select(DataSource).where(DataSource.name.in_(values))):
        src.freshness_threshold_s = int(values[src.name])
    session.commit()
