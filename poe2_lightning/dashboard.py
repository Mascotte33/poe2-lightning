"""Streamlit dashboard (D-006). Run from the repo root: python -m streamlit run poe2_lightning/dashboard.py

Read-mostly view over the existing read functions. Every league-dependent page reads with the sidebar league's id.
No trade execution or automation (D-001).
"""
from pathlib import Path

import plotly.express as px
import streamlit as st
from sqlalchemy import inspect, select

from poe2_lightning import alerts, builds, db, market, paper, portfolio, signals, trade, tuning, worker
from poe2_lightning import ui_strings as T
from poe2_lightning.analytics import MIN_POINTS
from poe2_lightning.config import settings
from poe2_lightning.http import Client, SourceError
from poe2_lightning.ingest import SOURCES, source_freshness
from poe2_lightning.leagues import default_league, league_select
from poe2_lightning.log import setup_logging
from poe2_lightning.models import (Asset, DataSource, League, OpportunityScore, PaperTradingSession, Portfolio,
                                   SourceStatus)

PAGE_SIZE = 50
GLOBAL_SOURCES = {"trade2_leagues", "cx_history"}  # collected once for all leagues (league_id NULL)


@st.cache_resource
def _engine(url):
    return db.make_engine(url)


def _paging(key):
    n = st.number_input(T.PAGE, min_value=1, value=1, step=1, key=key)
    return dict(limit=PAGE_SIZE, offset=(int(n) - 1) * PAGE_SIZE)


def _table(rows):
    if not rows:
        st.info(T.NO_DATA)
        return
    st.dataframe([{k: str(v) if isinstance(v, (dict, list)) else v for k, v in r.items()} for r in rows],
                 hide_index=True)


def _category(key):
    c = st.selectbox(T.CATEGORY, [T.ALL] + list(market.CATEGORY_SOURCE), key=key)
    return None if c == T.ALL else c


def _asset(s, lg, key):
    """Asset id picked from what this league has prices for, or None."""
    names = {r["asset_id"]: f'{r["name"]} ({r["category"]})'
             for r in market.market_snapshot(s, lg, limit=market.MAX_PAGE)}
    return st.selectbox(T.ASSET, list(names), format_func=names.get, key=key) if names else None


def overview(s, lg):
    st.subheader(T.FRESHNESS)
    st.dataframe([dict(source=n, scope="all leagues" if n in GLOBAL_SOURCES else "this league",
                       freshness=source_freshness(s, n, None if n in GLOBAL_SOURCES else lg)) for n in SOURCES],
                 hide_index=True)
    st.subheader(T.CATALOG)
    st.dataframe(market.categories(s), hide_index=True)


def snapshot(s, lg):
    st.caption(T.STATUS_NOTE)
    _table(market.market_snapshot(s, lg, _category("snap_cat"), **_paging("snap_page")))


def history(s, lg):
    aid = _asset(s, lg, "hist_asset")
    if aid is None:
        return st.info(T.NO_DATA)
    rows = market.price_history(s, lg, aid, limit=market.MAX_PAGE)
    st.plotly_chart(px.line(x=[r["ts"] for r in rows], y=[r["value"] for r in rows],
                            labels=dict(x="time", y=rows[0]["reference_currency"])))
    st.caption(T.STATUS_NOTE)
    _table(rows)
    listings(s, lg, aid)


def listings(s, lg, aid):
    st.subheader(T.LISTINGS)
    st.caption(T.LISTINGS_NOTE)
    if not st.button(T.LISTINGS_FIND):
        return
    try:
        a = s.get(Asset, aid)
        r = trade.listings(Client(), s.get(League, lg).name, a.name, a.category.startswith("Unique"))
    except SourceError as e:
        return st.error(f"{T.LISTINGS_ERROR} {e}")
    st.markdown(T.LISTINGS_TOTAL.format(r["total"], r["url"]))
    for x in r["listings"]:
        st.write(f'{x["price"]} {x["currency"]} · {x["seller"]} · listed {x["indexed"]}')
        st.code(x["whisper"], language=None)  # the code block's copy button is the copy-whisper


def exchange(s, lg):
    st.caption(T.STATUS_NOTE)
    _table(market.currency_analysis(s, lg, st.number_input(T.HOURS, 1, 720, 24), **_paging("cx_page")))


def scanner(s, lg):
    _table(market.scan(s, lg, _category("scan_cat"), **_paging("scan_page")))
    st.subheader(T.SCORE_HISTORY)
    aid = _asset(s, lg, "score_asset")
    rows = [] if aid is None else s.execute(league_select(OpportunityScore, lg).where(
        OpportunityScore.asset_id == aid).order_by(OpportunityScore.ts)).scalars().all()
    if not rows:
        return st.info(T.NO_SCORES)
    st.plotly_chart(px.line(x=[r.ts for r in rows], y=[r.score for r in rows], labels=dict(x="time", y="score")))


def forecast(s, lg):
    st.warning(T.ESTIMATED_NOTE)
    aid = _asset(s, lg, "fc_asset")
    if aid is None:
        return st.info(T.NO_DATA)
    f = market.forecast(s, lg, aid, st.number_input(T.HORIZON, 1, 168, 24))
    if f is None:
        return st.info(T.NO_FORECAST)
    st.json(f)


def demand(s, lg):
    _table(signals.demand_signals(s, lg, _category("dem_cat"), **_paging("dem_page")))


def arbitrage(s, lg):
    st.caption(T.ARB_NOTE)
    _table(signals.arbitrage(s, lg))


def build_tracker(s, lg):
    text = st.text_area(T.BUILD_INPUT)
    if st.button(T.BUILD_IMPORT) and text.strip():
        try:
            b = builds.import_build(text.strip(), Client())
        except Exception as e:  # untrusted paste/link: any decode or fetch failure is a user-facing message
            return st.error(T.BUILD_ERROR.format(e))
        st.json({k: v for k, v in b.items() if k != "items"})
        st.subheader(T.BUILD_UNIQUES)
        _table(signals.build_watch(s, lg, b))


def portfolios(s, lg):
    with st.form("new_portfolio"):
        name = st.text_input(T.PORTFOLIO_NAME)
        if st.form_submit_button(T.PORTFOLIO_CREATE) and name.strip():
            portfolio.create_portfolio(s, lg, name.strip())
    ps = {p.id: p.name for p in s.scalars(league_select(Portfolio, lg))}
    if not ps:
        return st.info(T.NO_PORTFOLIO)
    pid = st.selectbox(T.PORTFOLIO_PICK, list(ps), format_func=ps.get)
    aid = _asset(s, lg, "pf_asset")
    if aid is not None:
        with st.form("record"):
            qty, note = st.number_input(T.QUANTITY, value=0.0), st.text_input(T.NOTE)
            if st.form_submit_button(T.RECORD):
                try:
                    portfolio.record(s, lg, pid, aid, qty, note=note or None)
                except ValueError as e:
                    st.error(T.RECORD_ERROR.format(e))
    v = portfolio.balances(s, lg, pid)
    c1, c2 = st.columns(2)
    c1.metric(T.TOTAL_DIVINE, v["total_divine"])
    c2.metric(T.TOTAL_EXALTED, v["total_exalted"])
    st.caption(T.STATUS_NOTE)
    _table(v["rows"])


def paper_trading(s, lg):
    st.warning(T.SIMULATED_NOTE)
    aid = _asset(s, lg, "pp_asset")
    if aid is not None:
        start = st.number_input(T.STARTING, 1.0, value=100.0)
        window = st.number_input(T.WINDOW, MIN_POINTS, 168, 6)
        if st.button(T.RUN):
            r = paper.run_paper(s, lg, aid, "trend", start, int(window),
                                spread_pct=paper.SPREAD_PCT, slippage_pct=paper.SLIPPAGE_PCT)
            st.subheader(T.PERFORMANCE)
            st.json(r["performance"])
            _table(r["trades"])
    runs = {p.id: f"#{p.id} {p.name} {p.created_at:%Y-%m-%d %H:%M}"
            for p in s.scalars(league_select(PaperTradingSession, lg))}
    if runs:
        st.subheader(T.SESSIONS)
        sid = st.selectbox(T.SESSION_PICK, list(runs), format_func=runs.get)
        b = paper.paper_balances(s, lg, sid)
        st.json({k: v for k, v in b.items() if k != "rows"})
        _table(b["rows"])


def compare(s, _lg):
    st.info(T.COMPARE_NOTE)
    assets = dict(s.execute(select(Asset.id, Asset.name).order_by(Asset.name)).all())
    if not assets:
        return st.info(T.NO_DATA)
    aid = st.selectbox(T.ASSET, list(assets), format_func=assets.get, key="cmp_asset")
    rows = [dict(league=lg.name, **(market.price_history(s, lg.id, aid, limit=1) or [{}])[0])
            for lg in s.scalars(select(League).order_by(League.id))]
    _table(rows)


def alerts_page(s, lg):
    st.caption(T.ALERTS_NOTE)
    rows = alerts.history(s, lg)
    if not rows:
        return st.info(T.NO_ALERTS)
    _table(rows)


def health(s, _lg):
    w = worker.worker_state(s)
    backups = sorted(Path(settings.backup_dir).glob("*.db"), key=lambda f: f.stat().st_mtime)
    c1, c2 = st.columns(2)
    c1.metric(T.WORKER, w["state"], help=T.WORKER_NOTE)
    c2.metric(T.LATEST_BACKUP, backups[-1].name if backups else "none")
    if "pid" in w:
        st.caption(f"pid {w['pid']}, started {w['started_at']}, last heartbeat {w['last_beat']}")
    st.caption(T.HEALTH_NOTE)
    q = (select(SourceStatus, DataSource.name, League.name).join(DataSource, DataSource.id == SourceStatus.source_id)
         .outerjoin(League, League.id == SourceStatus.league_id).order_by(DataSource.name, League.name))
    _table([dict(source=src, league=lg or "all leagues", last_attempt=st_.last_attempt,
                 last_success=st_.last_success, consecutive_failures=st_.consecutive_failures,
                 rate_limited_until=st_.rate_limited_until, last_error=st_.last_error)
            for st_, src, lg in s.execute(q)])
    if backups:
        restore(s, w, backups)


def restore(s, w, backups):
    st.subheader(T.RESTORE)
    pick = st.selectbox(T.RESTORE, backups[::-1], format_func=lambda f: f.name, label_visibility="collapsed")
    ok = st.checkbox(T.RESTORE_CONFIRM)
    if st.button(T.RESTORE_BUTTON, disabled=not ok):
        if w["state"] == "RUNNING":
            return st.error(T.RESTORE_WORKER)
        s.rollback()  # release this page's read transaction
        engine = _engine(settings.db_url)
        engine.dispose()
        prev = db.restore_db(pick, Path(settings.db_url.removeprefix("sqlite:///")))
        _engine.clear()
        st.success(T.RESTORE_DONE.format(pick.name, prev))


def watchlist(s, lg):
    st.subheader(T.WATCHLIST)
    st.caption(f"{T.DISCORD}: {'yes' if settings.discord_webhook_url.get_secret_value() else 'no'}")
    aid = _asset(s, lg, "watch_asset")
    if aid:
        with st.form("watch"):
            above, below = st.number_input(T.WATCH_ABOVE, min_value=0.0), st.number_input(T.WATCH_BELOW, min_value=0.0)
            prio = st.selectbox(T.WATCH_PRIORITY, [1, 2, 3], index=1)
            cool = st.number_input(T.WATCH_COOLDOWN, min_value=0, value=60)
            if st.form_submit_button(T.WATCH_SAVE):
                try:
                    alerts.set_watch(s, lg, aid, above or None, below or None, prio, int(cool) * 60)
                except ValueError as e:
                    st.error(T.WATCH_ERROR.format(e))
    ws = alerts.watches(s, lg)
    if not ws:
        return st.info(T.NO_WATCHES)
    _table([dict(id=w.id, asset=a.name, above=w.above, below=w.below, priority=w.priority,
                 cooldown_min=w.cooldown_s // 60, enabled=w.enabled) for w, a in ws])
    names = {w.id: a.name for w, a in ws}
    wid = st.selectbox(T.WATCH_PICK, list(names), format_func=names.get)
    if st.button(T.WATCH_DELETE):
        alerts.delete_watch(s, lg, wid)
        st.rerun()


def settings_page(s, lg):
    if st.button(T.BACKUP):
        path = db.backup_db(Path(settings.db_url.removeprefix("sqlite:///")))
        if path:
            st.success(T.BACKUP_DONE.format(path))
        else:
            st.info(T.BACKUP_NONE)
    watchlist(s, lg)
    st.subheader(T.THRESHOLDS)
    st.caption(T.THRESHOLDS_NOTE)
    fresh = tuning.freshness(s)
    with st.form("thresholds"):
        vals = {n: st.number_input(n, min_value=0.0, value=v) for n, v in tuning.load().items()}
        secs = {n: st.number_input(f"freshness {n} (s)", min_value=1, value=v) for n, v in fresh.items()}
        if st.form_submit_button(T.THRESHOLDS_SAVE):
            tuning.save(vals)
            tuning.set_freshness(s, secs)
            st.success(T.THRESHOLDS_DONE)
    if st.button(T.THRESHOLDS_RESET):
        tuning.save({})
        tuning.set_freshness(s, {n: SOURCES[n][2] for n in fresh if n in SOURCES})
        st.rerun()
    st.subheader(T.RESOURCES)
    st.dataframe([dict(name=n, value=str(getattr(settings, n)))
                  for n in ("data_dir", "log_dir", "backup_dir", "backup_keep", "retention_days", "log_level")],
                 hide_index=True)


PAGES = {T.OVERVIEW: overview, T.SNAPSHOT: snapshot, T.HISTORY: history, T.CX: exchange, T.SCANNER: scanner,
         T.FORECAST: forecast, T.DEMAND: demand, T.ARBITRAGE: arbitrage, T.BUILDS: build_tracker,
         T.PORTFOLIO: portfolios, T.PAPER: paper_trading, T.COMPARE: compare, T.ALERTS: alerts_page, T.HEALTH: health,
         T.SETTINGS: settings_page}


def main():
    st.set_page_config(page_title=T.TITLE, layout="wide")
    setup_logging("dashboard")  # its own process, so its own logs/dashboard.log
    tuning.load()
    engine = _engine(settings.db_url)
    if not inspect(engine).has_table(League.__tablename__):
        return st.warning(T.NO_LEAGUES)
    with db.make_session(engine)() as s:
        leagues = {lg.id: lg.name for lg in s.scalars(select(League).order_by(League.id))}
        if not leagues:
            return st.warning(T.NO_LEAGUES)
        dflt = default_league(s)
        ids = list(leagues)
        lg = st.sidebar.selectbox(T.LEAGUE, ids, index=ids.index(dflt.id) if dflt else 0, format_func=leagues.get)
        page = st.sidebar.radio(T.PAGE_SELECT, list(PAGES))
        st.title(f"{page} · {leagues[lg]}")
        PAGES[page](s, lg)


if __name__ == "__main__":  # streamlit runs the script as __main__; importing (tests) does not start the app
    main()
