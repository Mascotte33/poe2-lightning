"""Phase 8 dashboard on a fixture DB via Streamlit AppTest: every page loads, the sidebar league filters pages."""
from datetime import UTC, datetime, timedelta

import pytest
from streamlit.testing.v1 import AppTest
from test_collectors import FIX, FakeClient, _isolated_dirs, fixture  # noqa: F401
from test_phase6 import CODE, seed_cx, seed_ninja

from poe2_lightning import ui_strings as T
from poe2_lightning.config import settings
from poe2_lightning.dashboard import PAGES
from poe2_lightning.db import make_engine, make_session
from poe2_lightning.leagues import default_league, fetch_leagues
from poe2_lightning.models import Base, League

APP = str(FIX.parent.parent / "poe2_lightning" / "dashboard.py")
NOW = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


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
        at.radio(key="nav").set_value(page).run()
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


def test_selected_league_filters_snapshot(leagues):
    a, b = leagues
    values = lambda at: set(at.table[0].value["value"])  # noqa: E731
    assert 0.061 in values(app(T.SNAPSHOT, a)) and 0.07 not in values(app(T.SNAPSHOT, a))
    assert values(app(T.SNAPSHOT, b)) == {0.07}


def test_selected_league_filters_history_and_scanner(leagues):
    a, b = leagues
    assert len(app(T.HISTORY, a).table[0].value) == 12 and len(app(T.HISTORY, b).table[0].value) == 1
    assert set(app(T.SCANNER, b).table[0].value["value"]) == {0.07}
    assert not app(T.CX, b).table and len(app(T.CX, a).table[0].value) == 1


def test_estimated_and_simulated_labels(leagues):
    assert app(T.FORECAST).warning[0].value == T.ESTIMATED_NOTE
    assert app(T.PAPER).warning[0].value == T.SIMULATED_NOTE


def test_build_import_from_pasted_code(leagues):
    at = app(T.BUILDS)
    at.text_area[0].input(CODE)
    at.button[0].click().run()
    assert not at.exception and not at.error and at.table  # uniques listed, NO_PRICE for unpriced ones


def test_portfolio_create_and_record_in_selected_league(leagues):
    at = app(T.PORTFOLIO, leagues[0])
    at.text_input[0].input("main")
    at.button[0].click().run()
    at.number_input[0].set_value(30.0)
    at.button[1].click().run()
    assert not at.exception and not at.error
    assert set(at.table[0].value["quantity"]) == {30.0}
    assert app(T.PORTFOLIO, leagues[1]).info[0].value == T.NO_PORTFOLIO  # league B has none


def test_paper_run_lists_session(leagues):
    at = app(T.PAPER, leagues[0])
    at.button[0].click().run()
    assert not at.exception and at.selectbox(key=None) is not None and T.SESSIONS in [h.value for h in at.subheader]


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


def test_history_live_listings_show_whispers(leagues, monkeypatch):
    from poe2_lightning import trade
    seen = []
    w = "@SellerChar Hi, I would like to buy your chaos listed for 1 exalted"

    def fake(client, league, name, unique=True, online=True):
        seen.append((league, unique))
        return dict(total=1, url="https://example.invalid/x", listings=[
            dict(price=1, currency="exalted", seller="S#0", indexed="t", whisper=w)])
    monkeypatch.setattr(trade, "listings", fake)
    at = app(T.HISTORY, leagues[0])
    _by_label(at.button, T.LISTINGS_FIND).click().run()
    assert not at.exception and seen == [("Forbidden Rites", False)]  # a currency asset is searched by type
    assert [c.value for c in at.code] == [w]


def test_watchlist_form_saves_and_deletes(leagues):
    at = app(T.SETTINGS)
    above = next(n for n in at.number_input if n.label == T.WATCH_ABOVE)
    above.set_value(1.0)
    next(b for b in at.button if b.label == T.WATCH_SAVE).click().run()
    assert not at.exception and list(at.table[0].value["above"]) == [1.0]
    next(b for b in at.button if b.label == T.WATCH_DELETE).click().run()
    assert not at.exception and T.NO_WATCHES in [i.value for i in at.info]


def test_score_history_job_feeds_scanner_chart(leagues):
    at = app(T.SCANNER, leagues[0])
    assert at.info[-1].value == T.NO_SCORES
    from poe2_lightning import worker
    from poe2_lightning.models import OpportunityScore
    Session = make_session(make_engine(settings.db_url))
    for h in (2, 1):
        worker.run_job(Session, None, "scores", NOW - timedelta(hours=h))
    with Session() as s:
        rows = s.query(OpportunityScore).all()
        assert rows and {r.league_id for r in rows} <= set(leagues) and len({r.ts for r in rows}) == 2
    at = app(T.SCANNER, leagues[0])
    assert not [i for i in at.info if i.value == T.NO_SCORES] and at.get("plotly_chart")


def test_price_format():
    from poe2_lightning.dashboard import _price
    assert [_price(v) for v in (11966.4, 19.83, 0.000842, 7.02e-05, None)] == [
        "11,966", "19.8", "0.000842", "0.0000702", ""]
