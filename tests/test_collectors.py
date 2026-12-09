"""Collectors on recorded fixtures: source failure, malformed payload, stale data, duplicates. No live calls."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from poe2_lightning import config
from poe2_lightning.cx import backfill, collect_hour, last_complete_hour
from poe2_lightning.db import make_engine, make_session
from poe2_lightning.http import SourceError
from poe2_lightning.ingest import FRESH, STALE, UNAVAILABLE, get_source, read_status, source_freshness
from poe2_lightning.leagues import fetch_leagues
from poe2_lightning.models import Asset, Base, CurrencyRate, League, MarketSnapshot, PriceHistory, SourceStatus
from poe2_lightning.ninja import collect_exchange
from poe2_lightning.scout import collect_unique

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 3, 12, 30, tzinfo=UTC)
HOUR = 1796281200  # cx_hour.json: next_change_id - 3600


def fixture(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class FakeClient:
    """Answers get_json from {url substring: payload or exception}; records every URL asked for."""

    def __init__(self, routes):
        self.routes, self.urls, self.bodies = routes, [], []

    def get_json(self, url, body=None):
        self.urls.append(url)
        self.bodies.append(body)
        for key, answer in self.routes.items():
            if key in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise SourceError(f"HTTP 404 for {url}", 404)


@pytest.fixture(autouse=True)
def _isolated_dirs(tmp_path, monkeypatch):
    for name in ("data_dir", "log_dir", "backup_dir"):
        monkeypatch.setattr(config.settings, name, tmp_path / name)


@pytest.fixture
def session(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    Base.metadata.create_all(engine)
    with make_session(engine)() as s:
        fetch_leagues(s, FakeClient({"trade2/data/leagues": fixture("trade2_leagues.json")}), NOW)
        yield s


def league(s, name="Runes of Aldur"):
    return s.scalar(select(League).where(League.name == name))


def status(s, source, league_id=None):
    src = get_source(s, source)
    return s.scalar(select(SourceStatus).where(SourceStatus.source_id == src.id,
                                               SourceStatus.league_id.is_(None) if league_id is None
                                               else SourceStatus.league_id == league_id))


def count(s, model):
    return s.scalar(select(func.count()).select_from(model))


# --- trade2 leagues ---

def test_fetch_leagues_registers_and_records_success(session):
    assert s_names(session) >= {"Runes of Aldur", "Standard"}
    st = status(session, "trade2_leagues")
    assert st.last_success is not None and st.consecutive_failures == 0


def s_names(s):
    return set(s.scalars(select(League.name)))


def test_fetch_leagues_outage_is_recorded_not_raised(session):
    assert fetch_leagues(session, FakeClient({"leagues": SourceError("HTTP 503", 503)}), NOW) is None
    assert fetch_leagues(session, FakeClient({"leagues": {"result": []}}), NOW) is None
    st = status(session, "trade2_leagues")
    assert st.consecutive_failures == 2 and "no poe2 leagues" in st.last_error


# --- poe.ninja ---

def test_ninja_exchange_rows_carry_league_id(session):
    lg = league(session)
    client = FakeClient({"exchange": fixture("ninja_exchange_currency.json")})
    assert collect_exchange(session, client, lg, "Currency", NOW) == 3
    assert "league=Runes+of+Aldur" in client.urls[0] and "type=Currency" in client.urls[0]
    rows = session.scalars(select(PriceHistory)).all()
    assert {r.league_id for r in rows} == {lg.id}
    ex = session.scalar(select(PriceHistory).join(Asset).where(Asset.source_key == "ninja:exalted"))
    assert ex.value == 0.002014 and ex.reference_currency == "divine" and ex.quality_status == "AGGREGATED"
    assert ex.ts == NOW.replace(minute=0, tzinfo=None)


def test_scout_unique_rows(session):
    lg, client = league(session), FakeClient({"Uniques/ByCategory": fixture("scout_uniques_sanctum.json")})
    assert collect_unique(session, client, lg, "sanctum", NOW) == 3
    assert client.urls == ["https://api.poe2scout.com/poe2/Leagues/Runes%20of%20Aldur/Uniques/ByCategory"
                           "?category=sanctum&perPage=250&page=1&referenceCurrency=divine"]
    flame = session.scalar(select(PriceHistory).join(Asset).where(Asset.source_key == "scout:275"))
    assert round(flame.value, 2) == 7937.01 and flame.listing_count == 4 and flame.reference_currency == "divine"
    assert flame.league_id == lg.id and session.get(Asset, flame.asset_id).category == "UniqueSanctumRelics"


def test_scout_follows_pages(session):
    page = fixture("scout_uniques_sanctum.json")
    two = dict(page, Pages=2)
    client = FakeClient({"page=1&": two, "page=2&": dict(page, Items=[])})
    assert collect_unique(session, client, league(session), "sanctum", NOW) == 3 and len(client.urls) == 2


def test_duplicate_payload_is_skipped(session):
    lg, client = league(session), FakeClient({"exchange": fixture("ninja_exchange_currency.json")})
    collect_exchange(session, client, lg, "Currency", NOW)
    assert collect_exchange(session, client, lg, "Currency", NOW + timedelta(hours=1)) == 0
    assert count(session, PriceHistory) == 3 and count(session, MarketSnapshot) == 1


def test_same_hour_changed_payload_does_not_duplicate_rows(session):
    lg, payload = league(session), fixture("ninja_exchange_currency.json")
    collect_exchange(session, FakeClient({"exchange": payload}), lg, "Currency", NOW)
    payload["lines"][0]["primaryValue"] = 1.0
    assert collect_exchange(session, FakeClient({"exchange": payload}), lg, "Currency", NOW) == 0
    assert count(session, PriceHistory) == 3


@pytest.mark.parametrize("payload", [
    {"core": {"primary": "divine"}, "lines": [{"id": "x"}], "items": []},  # missing primaryValue
    {"lines": [{"id": "x", "primaryValue": 1.0}], "items": []},  # missing core
    ["not", "an", "object"],
])
def test_malformed_ninja_payload_is_source_error(session, payload):
    lg = league(session)
    assert collect_exchange(session, FakeClient({"exchange": payload}), lg, "Currency", NOW) is None
    st = status(session, "ninja_exchange", lg.id)
    assert st.consecutive_failures == 1 and "ValidationError" in st.last_error
    assert count(session, PriceHistory) == 0 and count(session, MarketSnapshot) == 0


@pytest.mark.parametrize("empty", [
    {"core": {"items": [], "rates": {}, "primary": "chaos"}, "lines": [], "items": []},
    {"lines": [], "items": []},  # live payload for a league with no data: no core at all
])
def test_ninja_unknown_league_empty_lines_is_source_error(session, empty):
    lg = league(session)
    assert collect_exchange(session, FakeClient({"exchange": empty}), lg, "Currency", NOW) is None
    assert "no data" in status(session, "ninja_exchange", lg.id).last_error


def test_failure_then_success_resets_status(session):
    lg = league(session)
    collect_exchange(session, FakeClient({"exchange": SourceError("HTTP 429", 429, retry_at=NOW.timestamp() + 60)}),
                     lg, "Currency", NOW)
    st = status(session, "ninja_exchange", lg.id)
    assert st.rate_limited_until is not None and st.consecutive_failures == 1
    collect_exchange(session, FakeClient({"exchange": fixture("ninja_exchange_currency.json")}), lg, "Currency", NOW)
    session.refresh(st)
    assert st.consecutive_failures == 0 and st.last_error is None and st.rate_limited_until is None


# --- freshness (STALE / UNAVAILABLE computed at read time) ---

def test_freshness(session):
    lg = league(session)
    assert source_freshness(session, "ninja_exchange", lg.id, NOW) == UNAVAILABLE
    collect_exchange(session, FakeClient({"exchange": fixture("ninja_exchange_currency.json")}), lg, "Currency", NOW)
    assert source_freshness(session, "ninja_exchange", lg.id, NOW + timedelta(hours=1)) == FRESH
    assert source_freshness(session, "ninja_exchange", lg.id, NOW + timedelta(hours=3)) == STALE
    row, src = session.scalars(select(PriceHistory)).first(), get_source(session, "ninja_exchange")
    assert read_status(row.quality_status, row.ts, src, NOW) == "AGGREGATED"
    assert read_status(row.quality_status, row.ts, src, NOW + timedelta(hours=3)) == STALE


# --- GGG CX history ---

def test_cx_hour_ingests_registered_leagues_only(session):
    now = datetime.fromtimestamp(HOUR + 3600 + 3600, UTC)
    assert collect_hour(session, FakeClient({str(HOUR): fixture("cx_hour.json")}), HOUR, now) == (4, 2)
    rows = session.scalars(select(CurrencyRate)).all()
    assert {r.league_id for r in rows} == {league(session).id, league(session, "Standard").id}
    assert all(r.quality_status == "HISTORICAL" for r in rows)
    uncut = session.scalar(select(CurrencyRate).join(Asset, Asset.id == CurrencyRate.base_asset_id)
                           .where(Asset.source_key == "cx:Metadata/Items/Gems/SkillGemUncut20"))
    assert (uncut.ratio_low, uncut.ratio_high, uncut.volume) == (2, 8, 11)
    dead = session.scalar(select(CurrencyRate).join(Asset, Asset.id == CurrencyRate.base_asset_id)
                          .where(Asset.source_key == "cx:Metadata/Items/Gems/SupportGemAilithLineage"))
    assert dead.ratio_low is None and dead.ratio_high is None  # no trades: ratios are 0, not a price
    assert count(session, MarketSnapshot) == 2  # one per league
    assert collect_hour(session, FakeClient({str(HOUR): fixture("cx_hour.json")}), HOUR, now) == (0, 2)


def test_cx_incomplete_hour_is_never_requested(session):
    now = datetime.fromtimestamp(HOUR + 3600 + 60, UTC)  # hour ended 1 min ago: inside the grace period
    with pytest.raises(ValueError):
        collect_hour(session, FakeClient({}), HOUR, now)
    assert last_complete_hour(now) < HOUR


def test_cx_404_and_empty_hour_are_source_errors(session):
    now = datetime.fromtimestamp(HOUR + 3 * 3600, UTC)
    assert collect_hour(session, FakeClient({}), HOUR, now) is None
    assert collect_hour(session, FakeClient({str(HOUR): fixture("cx_hour_incomplete.json")}), HOUR, now) is None
    st = status(session, "cx_history")
    assert st.consecutive_failures == 2 and "no markets" in st.last_error


def test_cx_malformed_is_source_error(session):
    bad = fixture("cx_hour.json")
    del bad["markets"][0]["market_pair"]
    now = datetime.fromtimestamp(HOUR + 3 * 3600, UTC)
    assert collect_hour(session, FakeClient({str(HOUR): bad}), HOUR, now) is None
    assert count(session, CurrencyRate) == 0


def test_backfill_skips_stored_and_incomplete_hours(session):
    now = datetime.fromtimestamp(HOUR + 3600 + 3600 + 1200, UTC)  # HOUR+1h is the last complete hour
    client = FakeClient({str(HOUR): fixture("cx_hour.json")})
    backfill(session, client, days=1, now=now)
    asked = [int(u.rsplit("/", 1)[1]) for u in client.urls]
    assert len(asked) == 24 and max(asked) == last_complete_hour(now) == HOUR + 3600
    assert count(session, CurrencyRate) == 4
    client.urls.clear()
    backfill(session, client, days=1, now=now)
    assert str(HOUR) not in " ".join(client.urls) and len(client.urls) == 23
