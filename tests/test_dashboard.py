"""Phase 8 dashboard on a fixture DB via Streamlit AppTest: every page loads, the sidebar league filters pages."""
from datetime import UTC, datetime, timedelta

import pytest
from streamlit.testing.v1 import AppTest
from test_collectors import FIX, FakeClient, _isolated_dirs, fixture  # noqa: F401
from test_phase6 import CODE, seed_cx, seed_ninja

from poe2_lightning import builds
from poe2_lightning import ui_strings as T
from poe2_lightning.config import settings
from poe2_lightning.dashboard import PAGES
from poe2_lightning.db import make_engine, make_session
from poe2_lightning.leagues import default_league, fetch_leagues
from poe2_lightning.models import Asset, Base, League

APP = str(FIX.parent.parent / "poe2_lightning" / "dashboard.py")
NOW = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


@pytest.fixture(autouse=True)
def _wiki_fixture(monkeypatch):
    """Build imports ask poe2wiki for item art: answer from the recorded response, never the live wiki."""
    from poe2_lightning.http import Client
    real = Client.get_json
    monkeypatch.setattr(Client, "get_json", lambda self, url, body=None: fixture("wiki_icons.json")
                        if url.startswith(builds.WIKI_API) else real(self, url, body))


@pytest.fixture
def leagues():
    """Fixture DB at settings.db_url: trade2 leagues + chaos priced 0.05 in league A, 0.07 in league B."""
    engine = make_engine(settings.db_url)
    Base.metadata.create_all(engine)
    with make_session(engine)() as s:
        fetch_leagues(s, FakeClient({"trade2/data/leagues": fixture("trade2_leagues.json")}), NOW)
        a = default_league(s).id
        b = s.query(League.id).filter(League.id != a).first()[0]
        seed_ninja(s, a, "exalted", 0.0025, ts=NOW)
        seed_cx(s, a, 400, 420, ts=NOW - timedelta(hours=1))
        for i in range(12):
            seed_ninja(s, a, "chaos", 0.05 + i * 0.001, ts=NOW - timedelta(hours=11 - i))
        seed_ninja(s, b, "chaos", 0.07, ts=NOW)
    engine.dispose()
    return a, b


def app(page=None, league=None):
    at = AppTest.from_file(APP, default_timeout=60).run()
    if league is not None:
        at.selectbox(key="league").set_value(league).run()
    if page is not None:
        at.segmented_control(key="nav").set_value(page).run()
    assert not at.exception, [e.message for e in at.exception]
    return at


@pytest.mark.parametrize("page", list(PAGES))
def test_every_page_loads(leagues, page):
    at = app(page)
    assert at.title[0].value.startswith(page)


def test_no_leagues_shows_hint():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception and at.warning[0].value == T.NO_LEAGUES


def test_default_league_preselected(leagues):
    assert app().selectbox(key="league").value == leagues[0]


def test_selected_league_filters_market_live_and_cx(leagues):
    a, b = leagues
    prices = lambda at: " ".join(at.table[0].value[T.PRICE])  # noqa: E731
    assert "0.061" in prices(app(T.MARKET, a)) and "0.07 " not in prices(app(T.MARKET, a))
    assert "0.07 " in prices(app(T.MARKET, b))
    assert "0.07 " in " ".join(app(T.LIVE, b).table[0].value[T.PRICE])
    assert len(app(T.ARBITRAGE, a).table) > len(app(T.ARBITRAGE, b).table)


def test_kpi_strip_on_every_page(leagues):
    at = app()
    assert [m.label for m in at.metric[:4]] == [T.KPI_AGE, T.KPI_SPIKES, T.KPI_EDGES, T.KPI_ALERTS]


def test_market_has_forecast_and_demand_columns(leagues):
    cols = app(T.MARKET).table[0].value.columns
    assert T.FORECAST_COL in cols and T.DEMAND_COL in cols


def test_build_import_from_pasted_code(leagues):
    at = app(T.BUILDS)
    at.text_area[0].input(CODE)
    at.button[0].click().run()
    assert not at.exception and not at.error and at.table  # uniques listed, NO_PRICE for unpriced ones
    items = " ".join(at.table[0].value[T.ITEM])
    assert "Dualstring_Bow_inventory_icon.png" in items  # rare Foe Blast (Twin Bow) shows its wiki base art



def test_build_item_opens_live_search(leagues, monkeypatch):
    import streamlit as st

    from poe2_lightning import trade

    def tick_first(df, **k):  # AppTest can't edit a data_editor: tick row 0, min blank, max 100
        df.loc[0, ["on", "min", "max"]] = [True, None, 100]
        return df
    monkeypatch.setattr(st, "data_editor", tick_first)
    seen = []
    monkeypatch.setattr(trade, "listings", lambda c, lg, name, unique=True, **k: seen.append((name, unique, k)) or dict(
        total=1, url="https://example.invalid/x", live="https://example.invalid/x/live",
        listings=[dict(price=v, currency="divine", seller="s", indexed="", whisper="") for v in (1, 2, 9)]))
    from poe2_lightning.http import Client
    real = Client.get_json
    monkeypatch.setattr(Client, "get_json", lambda self, url, body=None: fixture("trade2_stats.json")
                        if url == trade.STATS else real(self, url, body))
    at = app(T.BUILDS)
    at.text_area[0].input(CODE)
    at.button[0].click().run()
    box = at.selectbox(key="build_item")
    rare = next((i["name"], i["base"], i["rarity"]) for i in builds.import_build(CODE, None)["items"]
                if i["rarity"] == "RARE")  # a rare is searched by its base, not its random name
    box.set_value(rare).run()
    assert T.BUILD_MODS_HINT in [c.value for c in at.caption]  # the trade-style mod table is shown
    _by_label(at.button, T.LISTINGS_FIND).click().run()
    (name, unique, k), = seen
    assert not at.exception and not unique and name == rare[1]
    assert [f["value"] for f in k["stats"]] == [{"max": 100}]
    assert at.link_button[0].proto.url == "https://example.invalid/x/live"
    df = next(t.value for t in at.table if rare[1] in set(t.value.get(T.BUILD_BASE, [])))
    row = df.set_index(T.BUILD_BASE).loc[rare[1]]
    assert row[T.PRICE].startswith("2 ") and "ESTIMATED" in row[T.PRICE] and "1 listed" in row[T.PRICE]
    assert "[Live](https://example.invalid/x/live)" in row[T.BUY]  # Buy: Wiki · Trade · Live
    assert any(m.value.startswith("**Build ≈") for m in at.markdown)


def test_price_all_groups_by_slot_and_links_every_item(leagues, monkeypatch):
    from poe2_lightning import trade
    seen, fetched = [], []
    monkeypatch.setattr(trade, "listings", lambda c, lg, name, unique=True, **k: seen.append(name) or fetched.append(k["fetch"]) or dict(
        total=3, url=f"https://example.invalid/{len(seen)}", live=f"https://example.invalid/{len(seen)}/live",
        listings=[dict(price=4, currency="exalted", seller="s", indexed="", whisper="")]))
    at = app(T.BUILDS)
    at.text_area[0].input(CODE)
    at.button[0].click().run()
    _by_label(at.button, T.BUILD_PRICE_ALL).click().run()
    assert not at.exception and len(seen) == 19 and all(fetched)  # nothing market-priced in the fixture league
    assert [m.value for m in at.markdown if m.value.strip("*") in T.BUILD_GROUPS] == [f"**{g}**" for g in T.BUILD_GROUPS]
    buys = [b for t in at.table if T.BUY in t.value for b in t.value[T.BUY]]
    assert len(buys) == 19 and all("[Trade](https://example.invalid/" in b for b in buys)


def test_estimate_is_median_in_the_common_currency():
    from poe2_lightning.dashboard import _estimate
    ls = [dict(price=p, currency=c) for p, c in ((1, "exalted"), (0.5, "divine"), (40, "exalted"), (50, "exalted"))]
    assert _estimate(dict(total=7, listings=ls)) == dict(price=40, currency="exalted", n=7)
    assert _estimate(dict(total=0, listings=[])) is None


def test_build_total_counts_estimates_and_names_missing():
    from poe2_lightning.budget import total as _build_total
    names = [("U", "", "UNIQUE"), ("R", "Bow", "RARE"), ("X", "Ring", "RARE"), ("N", "Belt", "RARE")]
    prices = {"U": dict(asset_id=1)}
    est = {"R": dict(price=10, currency="exalted"), "N": None}
    assert _build_total(names, prices, est, {1: dict(divine=3.0)}, {"exalted": 0.01}) == (3.1, 1, ["X", "N"])

def test_build_find_item(leagues):
    at = app(T.BUILDS)
    _by_label(at.text_input, T.FIND_ITEM).set_value("CHAO").run()
    assert not at.exception and "chaos" in at.table[-1].value.iloc[0, 0]


def test_backup_button(leagues):
    at = app(T.SETTINGS)
    at.button[0].click().run()
    assert at.success[0].value.startswith(T.BACKUP_DONE.split("{")[0])
    assert "discord" not in str([d.value for d in at.table]).lower()


def _by_label(widgets, label):
    return next(w for w in widgets if w.label == label)


def test_thresholds_edit_persists_and_resets(leagues):
    from poe2_lightning import signals, tuning
    at = app(T.SETTINGS)
    _by_label(at.number_input, "arbitrage WIDE_SPREAD_PCT").set_value(0.5)
    _by_label(at.button, T.THRESHOLDS_SAVE).click().run()
    assert at.success[0].value == T.THRESHOLDS_DONE
    assert _by_label(app(T.SETTINGS).number_input, "arbitrage WIDE_SPREAD_PCT").value == 0.5
    assert signals.WIDE_SPREAD_PCT == 0.5
    _by_label(at.button, T.THRESHOLDS_RESET).click().run()
    assert signals.WIDE_SPREAD_PCT == tuning.DEFAULTS["arbitrage WIDE_SPREAD_PCT"]
    with pytest.raises(ValueError):
        tuning.save({"nope": 1})
    tuning.save({})


def test_restore_from_health_page(leagues):
    at = app(T.SETTINGS)
    at.button[0].click().run()  # take a backup
    at = app(T.HEALTH)
    assert _by_label(at.button, T.RESTORE_BUTTON).disabled
    at.checkbox[0].check().run()
    _by_label(at.button, T.RESTORE_BUTTON).click().run()
    assert not at.exception and at.success[0].value.startswith("Restored ")
    assert at.selectbox(key="league").value == leagues[0]  # restored DB still serves the leagues


def test_market_listings_link_to_official_site_without_whispers(leagues, monkeypatch):
    from poe2_lightning import trade
    seen = []

    def fake(client, league, name, unique=True, online=True, max_price=None, currency=None, stats=None):
        seen.append((league, unique, max_price, currency))
        return dict(total=1, url="https://example.invalid/x", live="https://example.invalid/x/live", listings=[
            dict(price=1, currency="exalted", seller="S#0", indexed="t", whisper="@S hi")])
    monkeypatch.setattr(trade, "listings", fake)
    at = app(T.MARKET, leagues[0])
    with make_session(make_engine(settings.db_url))() as s:
        chaos = s.query(Asset.id).filter(Asset.name == "chaos").scalar()
    at.selectbox(key="market_item").set_value(chaos).run()
    _by_label(at.button, T.LISTINGS_FIND).click().run()
    (league, unique, cap, cur), = seen
    assert not at.exception and (league, unique) == ("Forbidden Rites", False)  # a currency asset is searched by type
    assert cap == pytest.approx(0.061 * 0.7, rel=0.01) and cur  # default ceiling: 70% of market
    assert not at.code and [b.proto.url for b in at.link_button[:2]] == [
        "https://example.invalid/x/live", "https://example.invalid/x"]
    assert "S#0" in str(at.table[-1].value)


def test_watchlist_form_saves_and_deletes(leagues):
    at = app(T.SETTINGS)
    above = next(n for n in at.number_input if n.label == T.WATCH_ABOVE)
    above.set_value(1.0)
    next(b for b in at.button if b.label == T.WATCH_SAVE).click().run()
    assert not at.exception and list(at.table[0].value["above"]) == [1.0]
    next(b for b in at.button if b.label == T.WATCH_DELETE).click().run()
    assert not at.exception and T.NO_WATCHES in [i.value for i in at.info]


def test_score_history_job(leagues):
    from poe2_lightning import worker
    from poe2_lightning.models import OpportunityScore
    Session = make_session(make_engine(settings.db_url))
    for h in (2, 1):
        worker.run_job(Session, None, "scores", NOW - timedelta(hours=h))
    with Session() as s:
        rows = s.query(OpportunityScore).all()
        assert rows and {r.league_id for r in rows} <= set(leagues) and len({r.ts for r in rows}) == 2


def test_price_format():
    from poe2_lightning.dashboard import _price
    assert [_price(v) for v in (11966.4, 19.83, 0.000842, 7.02e-05, None)] == [
        "11,966", "19.8", "0.000842", "0.0000702", ""]


def test_verdict_flags_suspect_arbitrage():
    from poe2_lightning.dashboard import _verdict
    r = dict(base="exalted", edge_pct=6283722.1, spread_pct=0.0)
    assert "Suspect" in _verdict(r)
    assert "Suspect" in _verdict({**r, "edge_pct": 50, "spread_pct": None})
    assert "No:" in _verdict({**r, "edge_pct": 5, "spread_pct": 8})
    assert "Sell exalted" in _verdict({**r, "edge_pct": 12, "spread_pct": 8})
    assert "No: CX matches" in _verdict({**r, "edge_pct": -14, "spread_pct": 0.0})  # one price/hour, agrees
    assert "Suspect" in _verdict({**r, "edge_pct": 20, "spread_pct": 0.0})


def test_ended_league_offers_no_trade_search(leagues, monkeypatch):
    from poe2_lightning import trade
    from poe2_lightning.models import LeagueStatus
    monkeypatch.setattr(trade, "listings", lambda *a, **k: pytest.fail("trade2 rejects ended leagues"))
    with make_session(make_engine(settings.db_url))() as s:
        s.get(League, leagues[0]).status = LeagueStatus.ENDED
        s.commit()
        chaos = s.query(Asset.id).filter(Asset.name == "chaos").scalar()
    at = app(T.MARKET, leagues[0])
    at.selectbox(key="market_item").set_value(chaos).run()
    assert not at.exception and T.TRADE_ENDED in [i.value for i in at.info]
    at = app(T.BUILDS, leagues[0])
    at.text_area[0].input(CODE)
    at.button[0].click().run()
    assert _by_label(at.button, T.BUILD_PRICE_ALL).disabled
    assert any(T.TRADE_ENDED in c.value for c in at.caption)
    assert not any(k == "build_item" for k in (w.key for w in at.selectbox))
    assert all(T.BUY_HINT not in tb.value.to_csv() for tb in at.table)
