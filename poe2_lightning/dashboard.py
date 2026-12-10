"""Streamlit dashboard (D-006). Run from the repo root: python -m streamlit run poe2_lightning/dashboard.py

Read-mostly view over the existing read functions. Every league-dependent page reads with the sidebar league's id.
No trade execution or automation (D-001).
"""
import base64
import itertools
import logging
import re
import statistics
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import func, inspect, select

from poe2_lightning import alerts, budget, builds, db, market, signals, trade, tuning, worker
from poe2_lightning import ui_strings as T
from poe2_lightning.config import settings
from poe2_lightning.http import Client, SourceError
from poe2_lightning.ingest import SOURCES, _utc, source_freshness
from poe2_lightning.leagues import default_league
from poe2_lightning.log import setup_logging
from poe2_lightning.models import Asset, DataSource, League, LeagueStatus, SourceStatus

log = logging.getLogger("poe2_lightning.dashboard")
PAGE_SIZE = 50
GLOBAL_SOURCES = {"trade2_leagues", "cx_history"}  # collected once for all leagues (league_id NULL)
WIKI = "https://www.poe2wiki.net/wiki/"
CSS = """<style>
.block-container {padding-top: 1.2rem; max-width: 1500px}
header[data-testid="stHeader"] {display: none}
h1 {font-size: 1.5rem !important; padding: .4rem 0 !important}
.brand {font-size: 1.35rem; font-weight: 700; letter-spacing: .02em; color: #f2c14e; padding-top: .35rem}
.brand span {color: #8a8f98; font-weight: 400; font-size: .85rem; margin-left: .6rem}
div.st-key-market_cat label[data-selected="true"] {background: #23262e}
div.st-key-market_cat label[data-selected="true"] p {color: #f2c14e}
div.st-key-market_cat label[data-testid="stRadioOption"] > div > div:first-child {display: none}
div.st-key-market_cat label[data-testid="stRadioOption"] {padding: .3rem .5rem; border-radius: 6px; width: 100%;
  margin: 0}
div.st-key-market_cat img {height: 1.6em !important; max-height: 1.6em !important; vertical-align: middle;
  margin-right: .45rem}
.brand {white-space: nowrap; overflow: hidden; text-overflow: ellipsis}
div[class*="st-key-tbl_"] {border: 1px solid #262b35; border-radius: 8px; padding: 0 .6rem; background: #111318}
div[class*="st-key-tbl_"] th {text-transform: uppercase; font-size: .72rem; letter-spacing: .06em; color: #8a8f98;
  font-weight: 600}
div[class*="st-key-tbl_"] td {vertical-align: middle; padding-top: .3rem; padding-bottom: .3rem; white-space: nowrap}
div[class*="st-key-tbl_"] td p {white-space: nowrap !important}
div[class*="st-key-tbl_"] td img {display: inline; height: 2em; vertical-align: middle; margin-right: .4rem}
div[class*="st-key-tbl_"] td a {color: #7aa2f7; font-size: .85rem}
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


def _img(url):
    return f"![]({url}) " if url else ""


def _cur_icons(s, refs):
    """{'ninja:<currency id>': icon url} for showing a price's currency as its orb instead of a word."""
    return dict(s.execute(select(Asset.source_key, Asset.icon_url)
                          .where(Asset.source_key.in_([f"ninja:{c}" for c in refs]))).all())


def _money(v, ref, icons):
    cur = icons.get(f"ninja:{ref}")
    return f"{_price(v)} " + (f"![]({cur})" if cur else ref)


def _num(v, fmt):
    return "" if v is None else format(v, fmt)


def _when(dt, now=None):
    """Exact time plus age: 2026-12-09 14:05 UTC · 12 min ago."""
    if dt is None:
        return "never"
    dt = _utc(dt)
    m = int(((now or datetime.now(UTC)) - dt).total_seconds() // 60)
    age = f"{m} min ago" if m < 120 else f"{m // 60} h ago" if m < 2880 else f"{m // 1440} d ago"
    return f"{dt:%Y-%m-%d %H:%M} UTC \u00b7 {age}"


def market_page(s, lg):
    cats = [c for c in market.CATEGORY_SOURCE if c != "cx"]  # CX pairs live under Arbitrage and have no item art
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
    spikes = {d["asset_id"]: d["change_pct"] for d in signals.demand_spikes(s, lg)}
    table = []
    for r in rows:
        cur = ref_icons.get(f'ninja:{r["reference_currency"]}')
        ch = r["change"]
        table.append({
            T.ITEM: (f'![]({r["icon"]}) ' if r["icon"] else "") + f'**{r["name"]}**',
            T.PRICE: f'{_price(r["value"])} ' + (f"![]({cur})" if cur else r["reference_currency"]),
            T.LAST_7D: _spark(r["spark"]),
            T.CHANGE_7D: "" if ch is None else f':{"green" if ch >= 0 else "red"}[{ch:+.1f}%]',
            T.FORECAST_COL: _forecast(r["forecast"], r["value"]),
            T.DEMAND_COL: f':orange[\u25b2 {spikes[r["asset_id"]]:+.0f}%]' if r["asset_id"] in spikes else "",
            T.VOLUME: _num(r["volume"], ",.0f"), T.LISTINGS_COL: _num(r["listing_count"], ",.0f"),
            T.STATUS: r["status"], "": f'[Wiki]({WIKI + quote(r["name"].replace(" ", "_"))})'})
    with st.container(key="tbl_market"):
        st.table(table, hide_index=True, border="horizontal",
                 alt=f"{len(rows)} {_label(cat)} items with price, 7-day trend, forecast, demand and listings")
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
        listings(s, lg, r["name"], s.get(Asset, r["asset_id"]).category.startswith("Unique"), r["value"],
                 r["reference_currency"])


def _forecast(f, now_value):
    """24 h ESTIMATED price with direction; greyed when the fit is weak."""
    if f is None:
        return ""
    up = f["value"] >= now_value
    txt = f'{"\u2197" if up else "\u2198"} {_price(f["value"])}'
    return f":gray[{txt} (weak)]" if f["confidence"] < 0.3 else f':{"green" if up else "red"}[{txt}]'


def listings(s, lg, name, unique, value, currency, key="listings", stats=None):
    """Search trade2 with a max-price ceiling; links to the result and its live view (new listings stream in)."""
    st.subheader(T.LISTINGS)
    st.caption(T.LISTINGS_NOTE)
    c1, c2 = st.columns([1, 2], vertical_alignment="bottom")
    cap = c1.number_input(T.MAX_PRICE.format(currency), min_value=0.0, value=float(f"{value * 0.7:.3g}") if value else 0.0,
                          key=f"{key}_max", help=T.MAX_PRICE_HELP)
    if not c2.button(T.LISTINGS_FIND, key=f"{key}_find", type="primary"):
        return
    try:
        r = trade.listings(Client(), s.get(League, lg).name, name, unique,
                           max_price=cap or None, currency=currency, stats=stats)
    except SourceError as e:
        st.error(f"{T.LISTINGS_ERROR} {e}")
        return None
    with st.container(horizontal=True):
        st.link_button(T.OPEN_LIVE, r["live"], icon=":material/notifications_active:", type="primary")
        st.link_button(T.OPEN_TRADE.format(r["total"]), r["url"], icon=":material/open_in_new:")
    if r["listings"]:
        st.table([{T.PRICE: f'{x["price"]} {x["currency"]}', T.SELLER: x["seller"], T.LISTED: x["indexed"]}
                  for x in r["listings"]], hide_index=True,
                 alt=f'Cheapest {len(r["listings"])} online listings: price, seller, listed time')
    return r


def live_search(s, lg):
    """Suggested items to put a live search on: best Opportunity Score first, with a buy-below price."""
    st.caption(T.LIVE_NOTE)
    c1, c2 = st.columns(2, vertical_alignment="bottom")
    cat = c1.selectbox(T.CATEGORY, [T.ALL] + [c for c in market.CATEGORY_SOURCE if c != "cx"], key="live_cat")
    pct = c2.number_input(T.BUY_BELOW, 10, 95, 70, step=5, key="live_pct")
    rows = market.scan(s, lg, None if cat == T.ALL else cat, limit=25)
    if not rows:
        return st.info(T.NO_DATA)
    cur = _cur_icons(s, {r["reference_currency"] for r in rows})
    with st.container(key="tbl_live"):
        st.table([{T.ITEM: _img(r["icon"]) + f'**{r["name"]}**', T.CATEGORY: _label(r["category"]),
                   T.PRICE: _money(r["value"], r["reference_currency"], cur),
                   T.BUY_AT: ":green[\u2264] " + _money(r["value"] * pct / 100, r["reference_currency"], cur),
                   T.SCORE: f'{r["score"]:.0f}'} for r in rows],
                 hide_index=True, border="horizontal",
                 alt=f"{len(rows)} suggested items with market price and a buy-below price at {pct}%")
    names = {r["asset_id"]: r["name"] for r in rows}
    pick = st.selectbox(T.LIVE_PICK, list(names), format_func=names.get, index=None, placeholder=T.LIVE_PICK_HINT,
                        key="live_item")
    if pick is not None:
        r = next(r for r in rows if r["asset_id"] == pick)
        listings(s, lg, r["name"], r["category"].startswith("Unique"), r["value"] * pct / 100 / 0.7,
                 r["reference_currency"], key="live")


SUSPECT_GAP_PCT = 100.0
MATCH_PCT = 15.0  # a 0%-spread pair this close to poe.ninja agrees with it; not proof of profit either way


def _verdict(r):
    gap, spread = r["edge_pct"], r["spread_pct"]
    if spread == 0 and abs(gap) <= MATCH_PCT:
        return ":gray[No: CX matches poe.ninja]"
    if not spread or abs(gap) > SUSPECT_GAP_PCT:  # 0% spread or a 1000x gap = thin or mismatched pair, not profit
        return ":gray[Suspect data: thin or mismatched pair]"
    if abs(gap) <= spread:
        return ":gray[No: gap smaller than the CX spread]"
    return f':green[Sell {r["base"]} on CX]' if gap > 0 else f':green[Buy {r["base"]} on CX]'


def arbitrage(s, lg):
    st.caption(T.ARB_NOTE)
    rows = signals.arbitrage(s, lg)
    if not rows:
        st.info(T.NO_DATA)
    keys = {f'ninja:{r[c]}' for r in rows for c in ("ninja_base", "ninja_quote")}
    art = {k: (n, i) for k, n, i in s.execute(select(Asset.source_key, Asset.name, Asset.icon_url)
                                               .where(Asset.source_key.in_(keys)))}

    def side(r, c):  # poe.ninja name + orb icon; raw CX id only when the pair has no poe.ninja match
        return art.get(f'ninja:{r["ninja_" + c]}', (r[c], None))

    good, suspect = [], []
    for r in sorted(rows, key=lambda r: -abs(r["edge_pct"])):
        (bn, bi), (qn, qi) = side(r, "base"), side(r, "quote")
        v = _verdict({**r, "base": bn})
        q = _img(qi) or qn + " "
        row = {T.ARB_VERDICT: v, T.ARB_PAIR: f"{_img(bi)}**{bn}** \u2192 {_img(qi)}{qn}",
               T.ARB_CX: f'1 = {_price(r["cx_mid"])} {q}', T.ARB_NINJA: f'1 = {_price(r["ninja_implied"])} {q}',
               T.ARB_GAP: f':{"green" if r["edge_pct"] > 0 else "red"}[{r["edge_pct"]:+.1f}%]'
                          + (f' vs {r["spread_pct"]:.1f}% spread' if r["spread_pct"] else ""),
               T.VOLUME: _num(r["cx_volume"], ",.0f")}
        (suspect if "Suspect" in v else good).append(row)
    good.sort(key=lambda row: not row[T.ARB_VERDICT].startswith(":green"))  # tradeable first, stable by gap
    if good:
        with st.container(key="tbl_arb"):
            st.table(good, hide_index=True, border="horizontal",
                     alt=f"{len(good)} currency pairs: verdict, CX rate vs poe.ninja rate, gap and spread")
    if suspect:
        with st.expander(T.ARB_SUSPECT.format(len(suspect))), st.container(key="tbl_arb_suspect"):
            st.table(suspect, hide_index=True, border="horizontal",
                     alt=f"{len(suspect)} pairs with thin or mismatched data")
    with st.expander(T.CX):
        st.caption(T.STATUS_NOTE)
        _table(market.currency_analysis(s, lg, st.number_input(T.HOURS, 1, 720, 24), **_paging("cx_page")))


RARITY = {"UNIQUE": "orange", "RARE": "yellow", "MAGIC": "blue"}


@st.cache_data(ttl=86400)
def _stat_ids() -> dict:
    return trade.stat_ids(Client().get_json(trade.STATS))


def _estimate(r):
    """Median of the cheapest 5 listings in their most common currency, so one bait or stale listing can't set it."""
    xs = [x for x in r["listings"][:5] if x["price"]]
    if not xs:
        return None
    c = Counter(x["currency"] for x in xs).most_common(1)[0][0]
    return dict(price=statistics.median(x["price"] for x in xs if x["currency"] == c), currency=c, n=r["total"])


def _est_text(x, cur):
    if not x:
        return ":gray[no listing]"
    return _money(x["price"], x["currency"], cur) + " :orange[ESTIMATED]" + (f' · {x["n"]:,} listed' if "n" in x else "")


SLOTS = {"Weapon": 0, "Helmet": 1, "Body Armour": 1, "Gloves": 1, "Boots": 1,  # order = poe.ninja order
         "Amulet": 2, "Ring": 2, "Belt": 2, "Flask": 3, "Charm": 3}


def _slot_key(slot):
    """(group index into T.BUILD_GROUPS, order within the build page); no slot = jewels & other."""
    k = next((k for k, p in enumerate(SLOTS) if slot and slot.startswith(p)), None)
    return (4, len(SLOTS), "") if k is None else (list(SLOTS.values())[k], k, slot)


def _item_rows(names, prices, art, cur, est, links):
    rows = []
    for n, base, rar in names:
        p, icon, lk = prices.get(n), art.get(n) or art.get(base), links.get(n)
        c = RARITY.get(rar or "")
        buy = [f'[Wiki]({WIKI + quote(n.replace(" ", "_"))})']
        buy += [f'[Trade]({lk["url"]})', f'[Live]({lk["live"]})'] if lk else [T.BUY_HINT]
        rows.append({T.ITEM: _img(icon) + (f":{c}[**{n}**]" if c else f"**{n}**"), T.BUILD_BASE: base or "",
                     T.PRICE: _money(p["value"], p["reference_currency"], cur) if p
                     else _est_text(est[n], cur) if n in est else ":gray[no price]",
                     T.BUY: " \u00b7 ".join(buy)})
    return rows


def _remember(b, lg, n, r, priced):
    """Keep a search's Trade/Live links on the build, and its ESTIMATED price when the market has none."""
    b.setdefault("links", {}).setdefault(str(lg), {})[n] = dict(url=r["url"], live=r["live"])
    if not priced:
        b.setdefault("est", {}).setdefault(str(lg), {})[n] = _estimate(r)


def _price_all(s, lg, b, items, prices):
    todo = [i for i in items if i[0] not in b.get("links", {}).get(str(lg), {})]
    bar, c, failed = st.progress(0.0), Client(), []
    for k, (n, base, rar) in enumerate(todo):  # Client sleeps to stay inside trade2's rate limits
        bar.progress(k / len(todo), T.BUILD_PRICE_ALL_DOING.format(n, k + 1, len(todo)))
        try:
            r = trade.listings(c, s.get(League, lg).name, n if rar == "UNIQUE" or not base else base, rar == "UNIQUE",
                               fetch=n not in prices)  # market-priced: links only, half the calls
        except SourceError:
            failed.append(n)
            continue
        _remember(b, lg, n, r, n in prices)
    bar.empty()
    if failed:
        st.warning(T.BUILD_PRICE_ALL_FAILED.format(", ".join(failed)))


def _build_stats(b):
    """poe.ninja-style stat panel from PoB's own calcs saved in the code (old saved builds have none)."""
    stats = b.get("stats") or {}
    for title, rows in T.BUILD_STATS:
        rows = [f"{label} **{fmt.format(stats[k])}**" for label, k, fmt in rows if k in stats]
        if rows:
            with st.container(border=True):
                st.markdown(f"**{title.format(b.get('main') or '')}**  \n" + "  \n".join(rows))
    if stats:
        st.caption(T.BUILD_STATS_NOTE)


def _build_gems(b, art):
    """One card per socket group, main skill first; old saved builds only have names."""
    groups = b.get("groups") or [[(n, None, None) for n in g] for g in b["skills"]]
    st.markdown(f"**{T.BUILD_GEMS}**", help=T.BUILD_GEM_HELP)
    with st.container(horizontal=True):
        for g in sorted(groups, key=lambda g: g[0][0] != b.get("main")):
            with st.container(border=True, width=260):
                st.markdown("  \n".join(_img(art.get(n)) + (f"**{n}**" if i == 0 else n)
                                         + (f" \u00b7 {lvl}/{q or 0}" if lvl else "")
                                         for i, (n, lvl, q) in enumerate(g)))


def build_tracker(s, lg):
    text = st.text_area(T.BUILD_INPUT)
    if st.button(T.BUILD_IMPORT) and text.strip():
        try:
            st.session_state.build = b = builds.import_build(text.strip(), Client())
        except Exception as e:  # untrusted paste/link: any decode or fetch failure is a user-facing message
            return st.error(T.BUILD_ERROR.format(e))
        try:  # base-type art for rares (poe.ninja only has uniques); icons are cosmetic, never block import
            b["icons"] = builds.icons(Client().get_json(builds.icon_query(builds.icon_names(b["items"]))))
            builds.fill_bases(b["items"], b["icons"])
        except Exception:
            log.warning("poe2wiki icons unavailable", exc_info=True)
    prices = budget.all_prices(s, lg)
    cur = _cur_icons(s, {p["reference_currency"] for p in prices.values()})
    saved = budget.saved(s, lg)
    if saved:
        with st.container(horizontal=True, vertical_alignment="bottom"):
            sb = st.selectbox(T.BUILD_SAVED, saved, format_func=lambda x: x.name, index=None, key="build_saved")
            if st.button(T.BUILD_LOAD, disabled=sb is None):
                st.session_state.build = dict(sb.data)
            if st.button(T.BUILD_DELETE, disabled=sb is None):
                budget.delete(s, lg, sb.id)
                st.rerun()
    if b := st.session_state.get("build"):
        st.subheader(" \u00b7 ".join(x for x in (b["ascendancy"] or b["class_name"],
                                                 b["level"] and f'Level {b["level"]}') if x))
        items = budget.items(b)
        gems = sorted({g for sk in b["skills"] for g in sk})
        art = dict(s.execute(select(Asset.name, Asset.icon_url).where(
            Asset.name.in_({x for n, base, _ in items for x in (n, base) if x} | set(gems)),
            Asset.icon_url.is_not(None))).all())
        art = b.get("icons", {}) | art  # poe.ninja art wins where both exist
        st.caption(T.BUILD_NOTE.format(len(items), sum(i[0] in prices for i in items)) + " " + T.BUILD_RARES)
        if st.button(T.BUILD_PRICE_ALL, icon=":material/sell:", help=T.BUILD_PRICE_ALL_HELP):
            _price_all(s, lg, b, items, prices)
        left, right = st.columns([2, 1])
        tbl = left.container(key="tbl_build")  # filled after the search below, so a fresh rare estimate shows at once
        with right:
            _build_stats(b)
        pick = st.selectbox(T.LIVE_PICK, items, format_func=lambda i: i[0], index=None,
                            placeholder=T.LIVE_PICK_HINT, key="build_item")
        if pick:  # uniques search by name, everything else by base type (a rare's name is random)
            n, base, rar = pick
            p, stats = prices.get(n), None
            if rar != "UNIQUE" and (mods := next((i.get("mods") for i in b["items"] if i["name"] == n), None)):
                try:
                    filters, missed = trade.match_mods(mods, _stat_ids())
                except SourceError as e:
                    st.warning(f"{T.LISTINGS_ERROR} {e}")
                else:
                    texts = [t for _, t in mods if t not in missed]
                    st.caption(T.BUILD_MODS_HINT)  # trade-site style: tick a mod, min/max blank = any
                    rows = st.data_editor(pd.DataFrame({
                        "on": False, "mod": texts,
                        "min": pd.array([f.get("value", {}).get("min") for f in filters], dtype="Int64"),
                        "max": pd.array([None] * len(texts), dtype="Int64")}),
                        column_config={"on": st.column_config.CheckboxColumn("", width="small"),
                                       "mod": st.column_config.TextColumn(T.BUILD_MODS, disabled=True, width="large"),
                                       "min": st.column_config.NumberColumn(T.BUILD_MOD_MIN, step=1, width="small"),
                                       "max": st.column_config.NumberColumn(T.BUILD_MOD_MAX, step=1, width="small")},
                        hide_index=True, placeholder="", key=f"build_mods_{n}",
                        alt="Mods on this item; tick one to require it, min/max blank means any")
                    stats = []
                    for f, r in zip(filters, rows.itertuples()):
                        if r.on:
                            v = {k: int(x) for k, x in (("min", r.min), ("max", r.max)) if pd.notna(x)}
                            stats.append({"id": f["id"], **({"value": v} if v else {})})
                    if missed:
                        st.caption(T.BUILD_MODS_MISSED.format(", ".join(missed)))
            r = listings(s, lg, n if rar == "UNIQUE" or not base else base, rar == "UNIQUE",
                         p and p["value"], p["reference_currency"] if p else "exalted", key="build", stats=stats)
            if r is not None:  # listings matching the ticked mods = ESTIMATED price
                _remember(b, lg, n, r, p)
        est = b.get("est", {}).get(str(lg), {})
        cur |= _cur_icons(s, {x["currency"] for x in est.values() if x})
        total, n_est, missing = budget.value(s, lg, b, prices)
        with tbl:
            slot = {}
            for i in b["items"]:
                slot.setdefault(i["name"], i.get("slot"))
            links = b.get("links", {}).get(str(lg), {})
            ordered = sorted(items, key=lambda i: _slot_key(slot.get(i[0])))
            for g, grp in itertools.groupby(ordered, key=lambda i: _slot_key(slot.get(i[0]))[0]):
                grp = list(grp)
                with st.container(border=True):
                    st.markdown(f"**{T.BUILD_GROUPS[g]}**")
                    st.table(_item_rows(grp, prices, art, cur, est, links),
                             hide_index=True, border="horizontal",
                             alt=f"{T.BUILD_GROUPS[g]}: {len(grp)} items with icon, base, price and buy links")
            st.markdown(T.BUILD_TOTAL.format(total) + (T.BUILD_TOTAL_EST.format(n_est) if n_est else "")
                        + (T.BUILD_TOTAL_MISSING.format(len(missing), ", ".join(missing)) if missing else ""))
        with st.container(horizontal=True, vertical_alignment="bottom"):
            name = st.text_input(T.BUILD_NAME, value=b.get("ascendancy") or b.get("class_name") or "", max_chars=100)
            cap = st.number_input(T.BUILD_BUDGET, min_value=0.0, step=1.0, help=T.BUILD_BUDGET_HELP)
            if st.button(T.BUILD_SAVE) and name.strip():
                budget.save(s, lg, name, b, cap)
                st.toast(T.BUILD_SAVED_OK.format(name.strip()))
                st.rerun()  # the saved-builds picker is drawn above
        if cap and missing:
            st.caption(T.BUILD_BUDGET_PAUSED.format(len(missing)))
        if gems:
            _build_gems(b, art)
    q = st.text_input(T.FIND_ITEM, placeholder=T.FIND_ITEM_HINT).strip().lower()
    if q:
        hits = [r for n, r in sorted(prices.items()) if q in n.lower()][:30]
        if not hits:
            return st.info(T.NO_DATA)
        with st.container(key="tbl_find"):
            st.table([{T.ITEM: _img(r["icon"]) + f'**{r["name"]}**', T.CATEGORY: _label(r["category"]),
                       T.PRICE: _money(r["value"], r["reference_currency"], cur),
                       "": f'[Wiki]({WIKI + quote(r["name"].replace(" ", "_"))})'} for r in hits],
                     hide_index=True, border="horizontal", alt=f"{len(hits)} items matching the search")


def alerts_page(s, lg):
    st.caption(T.ALERTS_NOTE)
    rows = alerts.history(s, lg)
    if not rows:
        return st.info(T.NO_ALERTS)
    _table(rows)


def health(s, lg):
    w = worker.worker_state(s)
    backups = sorted(Path(settings.backup_dir).glob("*.db"), key=lambda f: f.stat().st_mtime)
    c1, c2 = st.columns(2)
    c1.metric(T.WORKER, w["state"], help=T.WORKER_NOTE, border=True)
    c2.metric(T.LATEST_BACKUP, backups[-1].name if backups else "none", border=True)
    if "pid" in w:
        st.caption(f"pid {w['pid']}, started {w['started_at']}, last heartbeat {w['last_beat']}")
    st.caption(T.HEALTH_NOTE)
    q = (select(SourceStatus, DataSource.name, League.name).join(DataSource, DataSource.id == SourceStatus.source_id)
         .outerjoin(League, League.id == SourceStatus.league_id).order_by(DataSource.name, League.name))
    now = datetime.now(UTC)
    _table([dict(source=src, league=name or "all leagues",
                 state=source_freshness(s, src, None if src in GLOBAL_SOURCES else lg, now) if src in SOURCES else "",
                 last_success=_when(st_.last_success, now), last_attempt=_when(st_.last_attempt, now),
                 failures=st_.consecutive_failures, rate_limited_until=st_.rate_limited_until,
                 last_error=st_.last_error)
            for st_, src, name in s.execute(q)])
    st.subheader(T.CATALOG)
    st.table(market.categories(s), hide_index=True, alt="Asset count per category across all leagues")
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


PAGES = {T.MARKET: market_page, T.LIVE: live_search, T.ARBITRAGE: arbitrage, T.BUILDS: build_tracker,
         T.ALERTS: alerts_page, T.HEALTH: health, T.SETTINGS: settings_page}


def kpis(s, lg):
    """One-glance strip: is the data current, and is there anything to act on? Each card names the page to open."""
    now = datetime.now(UTC)
    last = s.scalar(select(func.max(SourceStatus.last_success)).where(
        (SourceStatus.league_id == lg) | SourceStatus.league_id.is_(None)))
    age = None if last is None else int((now - _utc(last)).total_seconds() // 60)
    edges = sum(not _verdict(r).startswith(":gray") for r in signals.arbitrage(s, lg))
    recent = sum(_utc(a["created_at"]) > now - timedelta(hours=24) for a in alerts.history(s, lg))
    c = st.columns(4)
    c[0].metric(T.KPI_AGE, "none" if age is None else f"{age} min", border=True, help=_when(last, now))
    c[1].metric(T.KPI_SPIKES, len(signals.demand_spikes(s, lg, now=now)), border=True, help=T.KPI_SPIKES_HELP)
    c[2].metric(T.KPI_EDGES, edges, border=True, help=T.KPI_EDGES_HELP)
    c[3].metric(T.KPI_ALERTS, recent, border=True, help=T.KPI_ALERTS_HELP)


def main():
    st.set_page_config(page_title=T.TITLE, page_icon="\u26a1", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    setup_logging("dashboard")  # its own process, so its own logs/dashboard.log
    tuning.load()
    engine = _engine(settings.db_url)
    if not inspect(engine).has_table(League.__tablename__):
        return st.warning(T.NO_LEAGUES)
    with db.make_session(engine)() as s:
        # trade2 searches only active leagues; ended ones (poe.ninja history) stay in the DB but can't be picked
        leagues = {lg.id: lg.name for lg in s.scalars(
            select(League).where(League.status == LeagueStatus.ACTIVE).order_by(League.id))}
        if not leagues:
            return st.warning(T.NO_LEAGUES)
        dflt = default_league(s)
        ids = list(leagues)
        brand, pick = st.columns([3, 1], vertical_alignment="center")
        brand.markdown(f'<div class="brand">\u26a1 {T.TITLE}<span>{T.TAGLINE}</span></div>', unsafe_allow_html=True)
        lg = pick.selectbox(T.LEAGUE, ids, index=ids.index(dflt.id) if dflt else 0, format_func=leagues.get,
                            key="league", label_visibility="collapsed")
        kpis(s, lg)
        page = st.segmented_control(T.PAGE_SELECT, list(PAGES), default=T.MARKET, key="nav",
                                    label_visibility="collapsed") or T.MARKET
        st.title(f"{page} · {leagues[lg]}")
        PAGES[page](s, lg)


if __name__ == "__main__":  # streamlit runs the script as __main__; importing (tests) does not start the app
    main()
