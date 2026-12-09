"""v1.2 gap fixes on recorded fixtures: private leagues from CX, ninja image -> CX twin pairs."""
from datetime import UTC, datetime

from sqlalchemy import select
from test_collectors import HOUR, FakeClient, _isolated_dirs, fixture, league, session  # noqa: F401

from poe2_lightning import config, signals
from poe2_lightning.cx import collect_hour
from poe2_lightning.ingest import asset_ids
from poe2_lightning.leagues import sync_leagues
from poe2_lightning.models import Asset, LeagueStatus
from poe2_lightning.ninja import collect_exchange

PL = "Private Test League (PL00000)"
NOW = datetime.fromtimestamp(HOUR + 7200, UTC)


def test_private_league_tracked_only_when_configured(session, monkeypatch):
    monkeypatch.setattr(config.settings, "private_leagues", f" {PL} , other")
    assert collect_hour(session, FakeClient({str(HOUR): fixture("cx_hour.json")}), HOUR, NOW) == (6, 0)  # private markets no longer skipped
    lg = league(session, PL)
    assert lg.is_private and not lg.is_hardcore
    sync_leagues(session, fixture("trade2_leagues.json"), NOW)  # public list never names it
    assert league(session, PL).status == LeagueStatus.ACTIVE


def test_ninja_image_sets_cx_name(session):
    collect_exchange(session, FakeClient({"exchange": fixture("ninja_exchange_currency.json")}),
                     league(session), "Currency", NOW)
    ex = session.scalar(select(Asset).where(Asset.source_key == "ninja:exalted"))
    assert ex.cx_name == "CurrencyAddModToRare"


def test_cx_to_ninja_derives_unique_basenames_only(session):
    asset_ids(session, {"cx:Metadata/Items/Omen/Omen1": ("Omen1", "cx", None),
                        "cx:A/Dup": ("Dup", "cx", None), "cx:B/Dup": ("Dup", "cx", None),
                        "ninja:omen-one": ("Omen", "Omens", None), "ninja:dup": ("Dup", "Omens", None)})
    for key, name in (("ninja:omen-one", "Omen1"), ("ninja:dup", "Dup")):
        session.scalar(select(Asset).where(Asset.source_key == key)).cx_name = name
    twin = signals.cx_to_ninja(session)
    assert twin["Metadata/Items/Omen/Omen1"] == "omen-one"
    assert "A/Dup" not in twin and "B/Dup" not in twin  # ambiguous basename: no pair
    assert twin.items() >= signals.CX_TO_NINJA.items()
