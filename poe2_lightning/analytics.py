"""Pure analytics on one asset's price series: trend, Opportunity Score, ESTIMATED prediction.

No DB access, no clock: same inputs -> same outputs. A series is [(ts, value), ...] from ONE league.
Scores rank market observations only; they never trigger a trade (D-001).
"""

from datetime import datetime
from statistics import StatisticsError, correlation, fmean, linear_regression

from poe2_lightning.ingest import FRESH, STALE, UNAVAILABLE
from poe2_lightning.models import QualityStatus

UP, DOWN, FLAT, UNKNOWN = "UP", "DOWN", "FLAT", "UNKNOWN"
MIN_POINTS = 3            # fewer -> UNKNOWN trend, no prediction
FULL_POINTS = 24          # a day of hourly points = full sample confidence
FLAT_PCT_PER_DAY = 2.0    # |slope| below this (% of mean value per day) reads as FLAT
MAX_PCT_PER_DAY = 20.0    # momentum component saturates here
LIQUID_VOLUME = 10_000.0  # volume (reference currency) that counts as fully liquid (exchange categories)
LIQUID_LISTINGS = 100.0  # listing count that counts as fully liquid (unique categories carry listings, not volume)
FRESHNESS_FACTOR = {FRESH: 1.0, STALE: 0.5, UNAVAILABLE: 0.25}


def _fit(series):
    """(slope per hour, intercept, r², first ts) of a least-squares line; None if it can't be fitted."""
    if len(series) < MIN_POINTS:
        return None
    t0 = series[0][0]
    xs = [(ts - t0).total_seconds() / 3600 for ts, _ in series]
    ys = [v for _, v in series]
    try:
        slope, intercept = linear_regression(xs, ys)
    except StatisticsError:  # all points at the same ts
        return None
    try:
        r2 = correlation(xs, ys) ** 2
    except StatisticsError:  # constant values: a perfect flat line
        r2 = 1.0
    return slope, intercept, r2, t0


def trend(series: list[tuple[datetime, float]]) -> dict:
    """Direction (UP/DOWN/FLAT/UNKNOWN), slope as % of mean value per day, fit quality r², point count."""
    fit = _fit(series)
    if fit is None or fmean(v for _, v in series) <= 0:
        return dict(direction=UNKNOWN, pct_per_day=None, r2=None, points=len(series))
    slope, _, r2, _ = fit
    pct = slope * 24 / fmean(v for _, v in series) * 100
    direction = FLAT if abs(pct) < FLAT_PCT_PER_DAY else UP if pct > 0 else DOWN
    return dict(direction=direction, pct_per_day=round(pct, 4), r2=round(r2, 4), points=len(series))


def opportunity_score(series, volume: float | None, freshness: str, estimated_input: bool = False,
                      listings: int | None = None) -> dict:
    """Score 0–100 + confidence 0–1. Equal-weight components (D-007): momentum, trend consistency, liquidity.

    Liquidity: volume, else listing count (uniques); neither scores liquidity 0; STALE/UNAVAILABLE source multiplies score and confidence down;
    STALE/ESTIMATED/SIMULATED inputs cap confidence at 0.5 (no high-confidence output from them).
    """
    t = trend(series)
    if t["direction"] == UNKNOWN:
        momentum = consistency = 0.0
    else:
        momentum = min(1.0, max(0.0, 0.5 + t["pct_per_day"] / (2 * MAX_PCT_PER_DAY)))
        consistency = t["r2"]
    liquidity = min(1.0, volume / LIQUID_VOLUME) if volume else min(1.0, listings / LIQUID_LISTINGS) if listings else 0.0
    components = dict(momentum=round(momentum, 4), consistency=round(consistency, 4), liquidity=round(liquidity, 4))
    factor = FRESHNESS_FACTOR[freshness]
    score = fmean(components.values()) * 100 * factor
    confidence = min(1.0, len(series) / FULL_POINTS) * factor * (1.0 if volume or listings else 0.7)
    if freshness != FRESH or estimated_input:
        confidence = min(confidence, 0.5)
    return dict(score=round(score, 1), confidence=round(confidence, 3), components=components,
                trend=t, freshness=freshness)


def predict(series, horizon_h: float) -> dict | None:
    """Linear extrapolation horizon_h hours past the last point. Always ESTIMATED; None if too few points."""
    fit = _fit(series)
    if fit is None:
        return None
    slope, intercept, r2, t0 = fit
    last_ts = series[-1][0]
    span_h = (last_ts - t0).total_seconds() / 3600
    x = span_h + horizon_h
    confidence = r2 * min(1.0, len(series) / FULL_POINTS) * min(1.0, span_h / horizon_h if horizon_h else 1.0)
    return dict(value=round(max(0.0, intercept + slope * x), 6), horizon_h=horizon_h,
                quality_status=QualityStatus.ESTIMATED, confidence=round(confidence, 3))
