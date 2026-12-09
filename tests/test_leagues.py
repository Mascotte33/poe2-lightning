import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from poe2_lightning import config
from poe2_lightning.db import make_engine, make_session
from poe2_lightning.leagues import default_league, league_select, sync_leagues, sync_past_leagues
from poe2_lightning.models import (
    Asset, Base, CurrencyRate, DataSource, League, LeagueStatus, MarketSnapshot, PriceHistory, SourceStatus,
)

T0 = datetime(2026, 12, 1, tzinfo=UTC)
PAYLOAD = json.loads((Path(__file__).parent / "fixtures" / "trade2_leagues.json").read_text(encoding="utf-8"))


def without(*names):
    return {"result": [lg for lg in PAYLOAD["result"] if lg["id"] not in names]}


@pytest.fixture(autouse=True)
def _isolated_dirs(tmp_path, monkeypatch):
    for name in ("data_dir", "log_dir", "backup_dir"):
        monkeypatch.setattr(config.settings, name, tmp_path / name)


@pytest.fixture
def session(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    Base.metadata.create_all(engine)
    with make_session(engine)() as s:
        yield s


def by_name(s):
    return {lg.name: lg for lg in s.scalars(select(League))}


def test_sync_registers_fixture_leagues_with_flags(session):
    new, ended = sync_leagues(session, PAYLOAD, T0)
    assert ended == [] and new == [lg["id"] for lg in PAYLOAD["result"]]
    lgs = by_name(session)
    assert lgs["HC Runes of Aldur"].is_hardcore and not lgs["HC Runes of Aldur"].is_permanent
    assert lgs["Hardcore"].is_hardcore and lgs["Hardcore"].is_permanent
    assert lgs["Standard"].is_permanent and not lgs["Standard"].is_hardcore
    assert not lgs["Runes of Aldur"].is_hardcore and not lgs["Runes of Aldur"].is_permanent
    assert all(lg.status == LeagueStatus.ACTIVE and lg.realm == "poe2" for lg in lgs.values())


def test_resync_is_idempotent_and_updates_last_seen(session):
    sync_leagues(session, PAYLOAD, T0)
    ids = {n: lg.id for n, lg in by_name(session).items()}
    assert sync_leagues(session, PAYLOAD, T0 + timedelta(hours=3)) == ([], [])
    lgs = by_name(session)
    assert {n: lg.id for n, lg in lgs.items()} == ids
    assert all(lg.last_seen.replace(tzinfo=UTC) == T0 + timedelta(hours=3) for lg in lgs.values())
    assert all(lg.first_seen.replace(tzinfo=UTC) == T0 for lg in lgs.values())


def test_missing_league_ends_not_deleted_and_can_return(session):
    sync_leagues(session, PAYLOAD, T0)
    assert sync_leagues(session, without("Runes of Aldur", "HC Runes of Aldur"), T0 + timedelta(hours=1)) == (
        [], ["Runes of Aldur", "HC Runes of Aldur"])
    lgs = by_name(session)
    assert len(lgs) == 6 and lgs["Runes of Aldur"].status == LeagueStatus.ENDED
    assert lgs["Runes of Aldur"].last_seen.replace(tzinfo=UTC) == T0  # last time it was actually listed
    assert sync_leagues(session, without("Runes of Aldur", "HC Runes of Aldur"), T0 + timedelta(hours=2)) == ([], [])
    sync_leagues(session, PAYLOAD, T0 + timedelta(hours=3))
    assert by_name(session)["Runes of Aldur"].status == LeagueStatus.ACTIVE


def test_new_league_detected(session):
    sync_leagues(session, without("Forbidden Rites"), T0)
    assert sync_leagues(session, PAYLOAD, T0 + timedelta(days=1)) == (["Forbidden Rites"], [])


@pytest.mark.parametrize("bad", [{"result": []}, {"result": [{"id": "X", "realm": "poe1"}]}, {"nope": 1}, {"result": [{"realm": "poe2"}]}])
def test_bad_payload_rejected_without_changes(session, bad):
    sync_leagues(session, PAYLOAD, T0)
    with pytest.raises(ValueError):  # pydantic ValidationError is a ValueError
        sync_leagues(session, bad, T0 + timedelta(hours=1))
    session.rollback()
    assert all(lg.status == LeagueStatus.ACTIVE for lg in by_name(session).values())


def test_default_league_rule(session):
    assert default_league(session) is None
    sync_leagues(session, PAYLOAD, T0)
    assert default_league(session).name == "Forbidden Rites"  # same first_seen: first listed wins
    sync_leagues(session, without("Forbidden Rites", "HC Forbidden Rites"), T0 + timedelta(hours=1))
    assert default_league(session).name == "Runes of Aldur"  # ended leagues are skipped
    payload = {"result": PAYLOAD["result"] + [{"id": "New League", "realm": "poe2", "text": "New League"}]}
    sync_leagues(session, payload, T0 + timedelta(days=90))
    assert default_league(session).name == "New League"  # newest wins
    sync_leagues(session, {"result": [{"id": "Standard", "realm": "poe2"}, {"id": "HC X", "realm": "poe2"}]}, T0 + timedelta(days=91))
    assert default_league(session) is None  # only permanent / hardcore left


# --- league isolation ---------------------------------------------------------------------------

def _two_leagues_of_data(s):
    sync_leagues(s, PAYLOAD, T0)
    a, b = by_name(s)["Runes of Aldur"].id, by_name(s)["Forbidden Rites"].id
    s.add_all([DataSource(id=1, name="poe.ninja", kind="aggregator", base_url="https://poe.ninja", freshness_threshold_s=3600),
               Asset(id=1, source_key="divine", name="Divine Orb", category="currency"),
               Asset(id=2, source_key="exalted", name="Exalted Orb", category="currency")])
    s.commit()
    for lid in (a, b):
        common = dict(league_id=lid, ts=T0, source_id=1, quality_status="AGGREGATED")
        s.add_all([PriceHistory(asset_id=1, value=float(lid), reference_currency="exalted", **common),
                   CurrencyRate(base_asset_id=1, quote_asset_id=2, ratio_low=float(lid), **common),
                   MarketSnapshot(league_id=lid, ts=T0, source_id=1, record_count=1, raw_hash="h" * 64)])
    s.commit()
    return a, b


@pytest.mark.parametrize("model", [PriceHistory, CurrencyRate, MarketSnapshot])
def test_league_select_never_returns_other_league_rows(session, model):
    a, b = _two_leagues_of_data(session)
    for lid in (a, b):
        rows = session.scalars(league_select(model, lid)).all()
        assert rows and {r.league_id for r in rows} == {lid}
    ended_free = [lg.id for lg in by_name(session).values() if lg.id not in (a, b)]
    assert session.scalars(league_select(model, ended_free[0])).all() == []


def test_league_select_composes_and_stays_scoped(session):
    a, _ = _two_leagues_of_data(session)
    q = league_select(PriceHistory, a).where(PriceHistory.asset_id == 1).order_by(PriceHistory.ts)
    assert [r.value for r in session.scalars(q)] == [float(a)]


@pytest.mark.parametrize("league_id", [None, "1", 1.0, True])
def test_league_select_requires_int_league_id(league_id):
    with pytest.raises(TypeError):
        league_select(PriceHistory, league_id)


@pytest.mark.parametrize("model", [League, DataSource, Asset, SourceStatus])
def test_league_select_rejects_non_league_tables(model):
    with pytest.raises(TypeError):
        league_select(model, 1)



def test_default_league_pinned_by_setting(session, monkeypatch):
    from poe2_lightning.config import settings
    sync_leagues(session, PAYLOAD, T0)
    monkeypatch.setattr(settings, "default_league", "Runes of Aldur")
    assert default_league(session).name == "Runes of Aldur"  # pin beats the same-first_seen tie
    monkeypatch.setattr(settings, "default_league", "No Such League")
    assert default_league(session).name == "Forbidden Rites"  # unknown pin falls back to the rule


def test_past_ninja_leagues_registered_as_ended(session):
    sync_leagues(session, without("Runes of Aldur", "HC Runes of Aldur"), T0)
    session.delete(by_name(session)["Forbidden Rites"])  # trade2 still lists it: stays active, so drop it here
    session.commit()
    index = json.loads((Path(__file__).parent / "fixtures" / "ninja_index_state.json").read_text(encoding="utf-8"))
    names = sync_past_leagues(session, index, T0)
    assert set(names) == {"Forbidden Rites", "Runes of Aldur", "HC Forbidden Rites", "HC Runes of Aldur"}
    lgs = by_name(session)
    assert lgs["Forbidden Rites"].status == LeagueStatus.ENDED and not lgs["Forbidden Rites"].is_hardcore
    assert lgs["HC Forbidden Rites"].status == LeagueStatus.ACTIVE  # known league keeps its trade2 status
    assert lgs["HC Runes of Aldur"].is_hardcore and lgs["HC Runes of Aldur"].status == LeagueStatus.ENDED
    assert lgs["Standard"].status == LeagueStatus.ACTIVE  # trade2 stays the authority on active leagues
    assert sync_past_leagues(session, index, T0) == names and len(by_name(session)) == len(lgs)  # idempotent
    assert default_league(session) is None or default_league(session).status == LeagueStatus.ACTIVE
