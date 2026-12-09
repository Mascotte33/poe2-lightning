"""Streamlit dashboard (D-006). Run from the repo root: python -m streamlit run poe2_lightning/dashboard.py

Read-mostly view over the existing read functions. Every league-dependent page reads with the sidebar league's id.
No trade execution or automation (D-001).
"""
import base64
import re
from pathlib import Path
from urllib.parse import quote

import plotly.express as px
import streamlit as st
from sqlalchemy import func, inspect, select

from poe2_lightning import alerts, builds, db, market, paper, portfolio, signals, trade, tuning, worker
from poe2_lightning import ui_strings as T
from poe2_lightning.analytics import MIN_POINTS
from poe2_lightning.config import settings
from poe2_lightning.http import Client, SourceError
from poe2_lightning.ingest import SOURCES, source_freshness
from poe2_lightning.leagues import default_league, league_select
from poe2_lightning.log import setup_logging
from poe2_lightning.models import (Asset, DataSource, League, LeagueStatus, OpportunityScore, PaperTradingSession, Portfolio,
                                   SourceStatus)

PAGE_SIZE = 50
GLOBAL_SOURCES = {"trade2_leagues", "cx_history"}  # collected once for all leagues (league_id NULL)
WIKI = "https://www.poe2wiki.net/wiki/"
CSS = """<style>
.block-container {padding-top: 1.2rem; max-width: 1500px}
header[data-testid="stHeader"] {display: none}
h1 {font-size: 1.5rem !important; padding: .4rem 0 !important}
.brand {font-size: 1.35rem; font-weight: 700; letter-spacing: .02em; color: #f2c14e; padding-top: .35rem}
.brand span {color: #8a8f98; font-weight: 400; font-size: .85rem; margin-left: .6rem}
div.st-key-nav div[role="radiogroup"] {gap: .15rem; flex-wrap: wrap; border-bottom: 1px solid #2a2e36;
  padding-bottom: .4rem}
div.st-key-nav label[data-testid="stRadioOption"] {padding: .25rem .7rem; border-radius: 6px; margin: 0}
div.st-key-nav label[data-selected="true"], div.st-key-market_cat label[data-selected="true"] {background: #23262e}
div.st-key-nav label[data-selected="true"] p, div.st-key-market_cat label[data-selected="true"] p {color: #f2c14e}
div.st-key-nav label[data-testid="stRadioOption"] > div > div:first-child,
div.st-key-market_cat label[data-testid="stRadioOption"] > div > div:first-child {display: none}
div.st-key-market_cat label[data-testid="stRadioOption"] {padding: .3rem .5rem; border-radius: 6px; width: 100%;
  margin: 0}
div.st-key-market_cat img {height: 1.6em !important; max-height: 1.6em !important; vertical-align: middle;
  margin-right: .45rem}
.brand {white-space: nowrap; overflow: hidden; text-overflow: ellipsis}
div.st-key-market_table {border: 1px solid #262b35; border-radius: 8px; padding: 0 .6rem; background: #111318}
div.st-key-market_table th {text-transform: uppercase; font-size: .72rem; letter-spacing: .06em; color: #8a8f98;
  font-weight: 600}
div.st-key-market_table td {vertical-align: middle; padding-top: .3rem; padding-bottom: .3rem; white-space: nowrap}
div.st-key-market_table td p {white-space: nowrap !important}
div.st-key-market_table td img {display: inline; height: 2em; vertical-align: middle; margin-right: .4rem}
div.st-key-market_table td a {color: #7aa2f7; font-size: .85rem}
</style>"""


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
    st.table([{k: str(v) if isinstance(v, (dict, list)) else v for k, v in r.items()} for r in rows],
              hide_index=True)


def _category(key):
    c = st.selectbox(T.CATEGORY, [T.ALL] + list(market.CATEGORY_SOURCE), key=key)
    return None if c == T.ALL else c


def _asset(s, lg, key):
    """Asset id picked from what this league has prices for, or None."""
    names = {r["asset_id"]: f'{r["name"]} ({r["category"]})'
             for r in market.market_snapshot(s, lg, limit=market.MAX_PAGE)}
    return st.selectbox(T.ASSET, list(names), format_func=names.get, key=key) if names else None


def _label(category):
    """LineageSupportGems -> Lineage Support Gems."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", category)


def _spark(vals):
    """Tiny inline SVG line (green up, red down) as a markdown image; poe2scout-style history cell."""
    vals = [v for v in vals or [] if v is not None]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    pts = " ".join(f"{i * 100 / (len(vals) - 1):.1f},{28 - (v - lo) / ((hi - lo) or 1) * 24:.1f}"
                   for i, v in enumerate(vals))
    col = "#4ade80" if vals[-1] >= vals[0] else "#f87171"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="30"><polyline points="{pts}" '
           f'fill="none" stroke="{col}" stroke-width="1.6"/></svg>')
    return f"![](data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()})"


def _price(v):
    if v is None: return ""
    return f"{v:,.0f}" if v >= 100 else f"{v:.3g}" if v >= 0.01 else f"{v:.7f}".rstrip("0")


def _num(v, fmt):
    return "" if v is None else format(v, fmt)


def market_page(s, lg):
    cats = [c for c in market.CATEGORY_SOURCE if c != "cx"]  # CX pairs have their own page and no item art
    icons = dict(s.execute(select(Asset.category, func.min(Asset.icon_url)).where(Asset.icon_url.is_not(None))
                           .group_by(Asset.category)).all())
    cat = st.sidebar.radio(T.CATEGORY, cats, key="market_cat", format_func=lambda c: (
        f"![]({icons[c]}) {_label(c)}" if c in icons else _label(c)))
    q = st.text_input(T.SEARCH, placeholder=T.SEARCH_HINT, label_visibility="collapsed").strip().lower()
    rows = [r for r in market.market_board(s, lg, cat) if q in r["name"].lower()]
    if not rows:
        return st.info(T.NO_DATA)
    refs = {r["reference_currency"] for r in rows}
    ref_icons = dict(s.execute(select(Asset.source_key, Asset.icon_url)
                               .where(Asset.source_key.in_([f"ninja:{c}" for c in refs]))).all())
    st.caption(T.MARKET_NOTE.format(len(rows), _label(cat), next(iter(refs)) if len(refs) == 1 else "mixed currencies",
                                    SOURCES[market.CATEGORY_SOURCE[cat]][0]))
    table = []
    for r in rows:
        cur = ref_icons.get(f'ninja:{r["reference_currency"]}')
        ch = r["change"]
        table.append({
            T.ITEM: (f'![]({r["icon"]}) ' if r["icon"] else "") + f'**{r["name"]}**',
            T.PRICE: f'{_price(r["value"])} ' + (f"![]({cur})" if cur else r["reference_currency"]),
            T.LAST_7D: _spark(r["spark"]),
            T.CHANGE_7D: "" if ch is None else f':{"green" if ch >= 0 else "red"}[{ch:+.1f}%]',
            T.VOLUME: _num(r["volume"], ",.0f"), T.LISTINGS_COL: _num(r["listing_count"], ",.0f"),
            T.STATUS: r["status"], "": f'[Wiki]({WIKI + quote(r["name"].replace(" ", "_"))})'})
    with st.container(key="market_table"):
        st.table(table, hide_index=True, border="horizontal",
                 alt=f"{len(rows)} {_label(cat)} items with price, 7-day trend, volume and listings")
    names = {r["asset_id"]: r["name"] for r in rows}
    pick = st.selectbox(T.DETAILS, list(names), format_func=names.get, index=None, placeholder=T.DETAILS_HINT,
                        key="market_item")
    if pick is not None:
        r = next(r for r in rows if r["asset_id"] == pick)
        st.subheader(r["name"])
        hist = market.price_history(s, lg, r["asset_id"], limit=market.MAX_PAGE)
        st.plotly_chart(px.line(x=[h["ts"] for h in hist], y=[h["value"] for h in hist],
                                labels=dict(x="time", y=r["reference_currency"]), template="plotly_dark",
                                color_discrete_sequence=["#f2c14e"]))
        listings(s, lg, r["asset_id"])


def overview(s, lg):
    st.subheader(T.FRESHNESS)
    st.table([dict(source=n, scope="all leagues" if n in GLOBAL_SOURCES else "this league",
                   freshness=source_freshness(s, n, None if n in GLOBAL_SOURCES else lg)) for n in SOURCES],
             hide_index=True)
    st.subheader(T.CATALOG)
    st.table(market.categories(s), hide_index=True)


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
    st.table([dict(name=n, value=str(getattr(settings, n)))
              for n in ("data_dir", "log_dir", "backup_dir", "backup_keep", "retention_days", "log_level")],
             hide_index=True)


PAGES = {T.MARKET: market_page, T.OVERVIEW: overview, T.SNAPSHOT: snapshot, T.HISTORY: history, T.CX: exchange, T.SCANNER: scanner,
         T.FORECAST: forecast, T.DEMAND: demand, T.ARBITRAGE: arbitrage, T.BUILDS: build_tracker,
         T.PORTFOLIO: portfolios, T.PAPER: paper_trading, T.COMPARE: compare, T.ALERTS: alerts_page, T.HEALTH: health,
         T.SETTINGS: settings_page}


def main():
    st.set_page_config(page_title=T.TITLE, page_icon="\u26a1", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    setup_logging("dashboard")  # its own process, so its own logs/dashboard.log
    tuning.load()
    engine = _engine(settings.db_url)
    if not inspect(engine).has_table(League.__tablename__):
        return st.warning(T.NO_LEAGUES)
    with db.make_session(engine)() as s:
        leagues = {lg.id: lg.name + (T.ENDED_SUFFIX if lg.status == LeagueStatus.ENDED else "")
                   for lg in s.scalars(select(League).order_by(League.status, League.id))}
        if not leagues:
            return st.warning(T.NO_LEAGUES)
        dflt = default_league(s)
        ids = list(leagues)
        brand, pick = st.columns([3, 1], vertical_alignment="center")
        brand.markdown(f'<div class="brand">\u26a1 {T.TITLE}<span>{T.TAGLINE}</span></div>', unsafe_allow_html=True)
        lg = pick.selectbox(T.LEAGUE, ids, index=ids.index(dflt.id) if dflt else 0, format_func=leagues.get,
                            key="league", label_visibility="collapsed")
        page = st.radio(T.PAGE_SELECT, list(PAGES), horizontal=True, key="nav", label_visibility="collapsed")
        st.title(f"{page} · {leagues[lg]}")
        PAGES[page](s, lg)


if __name__ == "__main__":  # streamlit runs the script as __main__; importing (tests) does not start the app
    main()
