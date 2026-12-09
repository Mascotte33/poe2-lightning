"""Phase 5 analytics on fixed series and recorded fixtures: reproducible trend/score/forecast, league isolation."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from test_collectors import HOUR, NOW, FakeClient, _isolated_dirs, fixture, league, session  # noqa: F401

from poe2_lightning import analytics, market
from poe2_lightning.cx import collect_hour
from poe2_lightning.ingest import FRESH, STALE, UNAVAILABLE, asset_ids, get_source, insert_rows, run, source_freshness
from poe2_lightning.models import CurrencyRate, PriceHistory, QualityStatus, SourceStatus
from poe2_lightning.ninja import collect_exchange

T0 = datetime(2026, 12, 2, 12, tzinfo=UTC)
RISING = [(T0 + timedelta(hours=i), 100.0 + i) for i in range(24)]   # +1/h over 23 h
FALLING = [(t, 200.0 - 2 * i) for i, (t, _) in enumerate(RISING)]
FLATTISH = [(t, 50.0 + (i % 2) * 0.01) for i, (t, _) in enumerate(RISING)]


# --- pure analytics (fixed series) ---

def test_trend_fixed_series():
    up = analytics.trend(RISING)
    assert up == dict(direction="UP", pct_per_day=21.5247, r2=1.0, points=24)  # 24/111.5*100
    assert analytics.trend(FALLING)["direction"] == "DOWN"
    assert analytics.trend(FLATTISH)["direction"] == "FLAT"
    assert analytics.trend(RISING[:2])["direction"] == "UNKNOWN"
    assert analytics.trend([(T0, 5.0)] * 5)["direction"] == "UNKNOWN"  # all at one ts: no slope
    assert analytics.trend(RISING) == analytics.trend(list(RISING))  # reproducible


def test_score_fixed_series_and_penalties():
    full = analytics.opportunity_score(RISING, 5000, FRESH)
    assert (full["score"], full["confidence"]) == (83.3, 1.0)  # (momentum 1 + consistency 1 + liquidity .5) / 3
    assert full["components"] == dict(momentum=1.0, consistency=1.0, liquidity=0.5)
    stale = analytics.opportunity_score(RISING, 5000, STALE)
    assert (stale["score"], stale["confidence"]) == (41.7, 0.5)
    gone = analytics.opportunity_score(RISING, 5000, UNAVAILABLE)
    assert gone["score"] < stale["score"] and gone["confidence"] < stale["confidence"]
    no_volume = analytics.opportunity_score(RISING, None, FRESH)
    assert (no_volume["score"], no_volume["confidence"]) == (66.7, 0.7)
    few = analytics.opportunity_score(RISING[:6], 5000, FRESH)
    assert few["confidence"] == 0.25
    assert analytics.opportunity_score(RISING, 5000, FRESH, estimated_input=True)["confidence"] == 0.5
    assert analytics.opportunity_score(FALLING, 5000, FRESH)["score"] < full["score"]
    assert analytics.opportunity_score(RISING[:2], 5000, FRESH)["components"]["momentum"] == 0.0
    assert all(0 <= analytics.opportunity_score(s, v, f)["score"] <= 100
               for s in (RISING, FALLING, FLATTISH) for v in (None, 1e9) for f in (FRESH, STALE, UNAVAILABLE))
    assert analytics.opportunity_score(RISING, 5000, FRESH) == full  # reproducible


def test_predict_is_estimated_with_confidence():
    p = analytics.predict(RISING, 24)
    assert p == dict(value=147.0, horizon_h=24, quality_status=QualityStatus.ESTIMATED, confidence=0.958)
    assert analytics.predict(RISING, 240)["confidence"] < p["confidence"]  # far horizon -> less sure
    assert analytics.predict(FALLING, 1000)["value"] == 0.0  # never a negative price
    assert analytics.predict(RISING[:2], 24) is None


# --- league-scoped market reads ---

def seed(s, league_id, key, values, start=T0, volume=5000.0, quality=QualityStatus.AGGREGATED):
    src = get_source(s, "ninja_exchange")
    aid = asset_ids(s, {f"ninja:{key}": (key, "Currency", None)})[f"ninja:{key}"]
    insert_rows(s, PriceHistory, [dict(league_id=league_id, asset_id=aid, ts=start + timedelta(hours=i), value=v,
                                       reference_currency="divine", volume=volume, listing_count=None,
                                       source_id=src.id, quality_status=quality) for i, v in enumerate(values)])
    s.commit()
    return aid


def ok(s, league_id, at):
    run(s, "ninja_exchange", league_id, lambda: None, lambda src, payload: None, at)


def test_price_history_paginated_and_league_scoped(session):
    a, b = league(session).id, league(session, "Standard").id
    aid = seed(session, a, "exalted", [v for _, v in RISING])
    seed(session, b, "exalted", [999.0] * 24)
    page1 = market.price_history(session, a, asset_id=aid, limit=10, now=T0 + timedelta(hours=24))
    page3 = market.price_history(session, a, asset_id=aid, limit=10, offset=20, now=T0 + timedelta(hours=24))
    assert [r["value"] for r in page1] == [123.0 - i for i in range(10)]  # newest first
    assert len(page3) == 4 and all(r["value"] != 999.0 for r in page1 + page3)
    assert page1[0]["status"] == "AGGREGATED" and page3[-1]["status"] == STALE  # 24 h old > 2 h threshold
    with pytest.raises(ValueError):
        market.price_history(session, a, limit=0)
    with pytest.raises(TypeError):
        market.price_history(session, None)


def test_market_snapshot_latest_per_asset(session):
    a, b = league(session).id, league(session, "Standard").id
    seed(session, a, "exalted", [1.0, 2.0, 3.0])
    seed(session, a, "chaos", [7.0])
    seed(session, b, "exalted", [500.0, 600.0, 700.0, 800.0])  # newer, but another league
    snap = market.market_snapshot(session, a, now=T0)
    assert [(r["name"], r["value"]) for r in snap] == [("chaos", 7.0), ("exalted", 3.0)]
    assert market.market_snapshot(session, a, category="UniqueJewels") == []


def test_market_board_series_change_and_league(session):
    a, b = league(session).id, league(session, "Standard").id
    seed(session, a, "exalted", [2.0, 3.0])
    seed(session, a, "chaos", [7.0])
    seed(session, b, "exalted", [500.0])  # another league
    board = market.market_board(session, a, "Currency", now=T0 + timedelta(hours=1))
    assert [(r["name"], r["value"], r["spark"], r["change"]) for r in board] == [
        ("chaos", 7.0, [7.0], None), ("exalted", 3.0, [2.0, 3.0], 50.0)]  # priciest first, one point -> no change
    assert market.market_board(session, a, "Currency", now=T0 + timedelta(days=9)) == []  # outside the window


def test_categories_come_from_real_sources(session):
    collect_exchange(session, FakeClient({"exchange": fixture("ninja_exchange_currency.json")}), league(session),
                     "Currency", NOW)
    cats = {c["category"]: c for c in market.categories(session)}
    assert cats["Currency"] == dict(category="Currency", source="ninja_exchange", assets=3)
    assert cats["UniqueJewels"]["source"] == "scout_unique" and cats["cx"]["source"] == "cx_history"


def test_currency_analysis_from_recorded_cx_hour(session):
    now = datetime.fromtimestamp(HOUR + 2 * 3600, UTC)
    collect_hour(session, FakeClient({str(HOUR): fixture("cx_hour.json")}), HOUR, now)
    std = market.currency_analysis(session, league(session, "Standard").id, now=now)
    uncut = next(r for r in std if r["base"] == "SkillGemUncut20")
    assert (uncut["ratio_low"], uncut["ratio_high"], uncut["mid"], uncut["spread_pct"], uncut["volume"]) \
        == (2, 8, 5.0, 300.0, 11)
    assert uncut["status"] == "HISTORICAL"
    assert [r["volume"] for r in std] == sorted((r["volume"] for r in std), reverse=True)
    roa = market.currency_analysis(session, league(session).id, now=now)
    assert len(roa) == 2 and not any(r["base"] == "SkillGemUncut20" for r in roa)  # Standard rows stay out
    dead = [r for r in roa if r["ratio_low"] is None]
    assert dead and all(r["mid"] is None and r["spread_pct"] is None for r in dead)  # no trades: no price
    later = market.currency_analysis(session, league(session).id, now=now + timedelta(hours=5))
    assert later[0]["status"] == STALE
    assert market.currency_analysis(session, league(session, "Hardcore").id, now=now) == []  # no CX rows there


def test_scan_scores_one_league_and_lowers_stale(session):
    a, b = league(session).id, league(session, "Standard").id
    now = T0 + timedelta(hours=23, minutes=30)
    seed(session, a, "riser", [v for _, v in RISING])
    seed(session, a, "faller", [v for _, v in FALLING])
    seed(session, b, "riser", [v for _, v in FALLING])  # same asset, other league: must not leak in
    ok(session, a, now)
    ranked = market.scan(session, a, now=now)
    assert [r["name"] for r in ranked] == ["riser", "faller"]
    assert ranked[0]["score"] == 83.3 and ranked[0]["freshness"] == FRESH
    assert ranked[0]["trend"]["direction"] == "UP"
    assert market.scan(session, a, now=now) == ranked  # reproducible
    assert market.scan(session, b, now=now)[0]["trend"]["direction"] == "DOWN"
    assert market.scan(session, b, now=now)[0]["freshness"] == UNAVAILABLE  # never collected for league b
    stale = market.scan(session, a, now=now + timedelta(hours=3), hours=48)
    assert stale[0]["freshness"] == STALE and stale[0]["score"] < ranked[0]["score"]
    assert stale[0]["confidence"] <= 0.5
    assert len(market.scan(session, a, limit=1, offset=1, now=now)) == 1


def test_scan_caps_confidence_for_estimated_inputs(session):
    a = league(session).id
    now = T0 + timedelta(hours=23, minutes=30)
    seed(session, a, "sim", [v for _, v in RISING], quality=QualityStatus.SIMULATED)
    ok(session, a, now)
    assert market.scan(session, a, now=now)[0]["confidence"] == 0.5


def test_forecast_is_estimated_and_league_scoped(session):
    a, b = league(session).id, league(session, "Standard").id
    aid = seed(session, a, "exalted", [v for _, v in RISING])
    f = market.forecast(session, a, aid, horizon_h=24, now=T0 + timedelta(hours=24))
    assert f["quality_status"] == "ESTIMATED" and f["value"] == 147.0
    assert market.forecast(session, b, aid, now=T0 + timedelta(hours=24)) is None


def test_source_freshness_is_read_only(session):
    before = session.scalar(select(func.count()).select_from(SourceStatus))
    assert source_freshness(session, "ninja_exchange", league(session).id, NOW) == UNAVAILABLE
    session.flush()
    assert session.scalar(select(func.count()).select_from(SourceStatus)) == before


def test_liquidity_uses_listings_when_no_volume():
    by_listings = analytics.opportunity_score(RISING, None, FRESH, listings=50)
    assert by_listings["components"]["liquidity"] == 0.5
    assert by_listings["confidence"] == analytics.opportunity_score(RISING, 5000, FRESH)["confidence"]
    assert analytics.opportunity_score(RISING, None, FRESH)["components"]["liquidity"] == 0.0


def test_currency_analysis_medians_ignore_one_junk_hour(session):
    now = datetime.fromtimestamp(HOUR + 2 * 3600, UTC)
    collect_hour(session, FakeClient({str(HOUR): fixture("cx_hour.json")}), HOUR, now)
    std = league(session, "Standard").id
    first = next(r for r in session.scalars(select(CurrencyRate).where(CurrencyRate.league_id == std))
                 if r.ratio_low == 2 and r.ratio_high == 8)  # SkillGemUncut20, mid 5, spread 300%
    for h, (lo, hi) in enumerate([(4, 5), (0.01, 1000)], 1):  # a normal hour, then a junk one
        session.add(CurrencyRate(league_id=std, ts=first.ts + timedelta(hours=h), base_asset_id=first.base_asset_id,
                                 quote_asset_id=first.quote_asset_id, ratio_low=lo, ratio_high=hi, volume=1,
                                 source_id=first.source_id, quality_status=first.quality_status))
    session.commit()
    uncut = next(r for r in market.currency_analysis(session, std, now=now) if r["base"] == "SkillGemUncut20")
    assert (uncut["ratio_low"], uncut["ratio_high"]) == (0.01, 1000)  # latest hour still shown as-is
    assert (uncut["mid"], uncut["spread_pct"]) == (5.0, 300.0)  # medians of (5, 4.5, 500) and (300, 25, ~1e7)
