"""Phase 6 on recorded fixtures and temp DBs: PoB build import, demand signals, build watch, same-league arbitrage."""
import base64
import zlib
from datetime import UTC, datetime, timedelta

import pytest
from test_collectors import FIX, _isolated_dirs, league, session  # noqa: F401

from poe2_lightning import builds, signals
from poe2_lightning.ingest import FRESH, UNAVAILABLE, asset_ids, get_source, insert_rows, run
from poe2_lightning.models import CurrencyRate, PriceHistory, QualityStatus

CODE = (FIX / "pob_pobbin_bVP8zkO37UC4.txt").read_text(encoding="utf-8")
T0 = datetime(2026, 12, 2, 12, tzinfo=UTC)
NOW = T0 + timedelta(hours=23, minutes=30)


class BytesClient:
    def __init__(self, body):
        self.body, self.urls = body, []

    def get_bytes(self, url):
        self.urls.append(url)
        return self.body


def code_of(xml: bytes) -> str:
    return base64.urlsafe_b64encode(zlib.compress(xml)).decode()


# --- build import ---

def test_decode_real_pobbin_build():
    b = builds.import_build(CODE, None)
    assert (b["source"], b["class_name"], b["ascendancy"], b["level"]) == ("pasted", "Huntress", "Amazon", 91)
    assert any("Bow Shot" in g for g in b["skills"]) and "Arakaali's Gift" in b["uniques"]
    assert len(b["items"]) == 19 and b["uniques"] == sorted(set(b["uniques"]))
    assert b["main"] == "Poisonburst Arrow" and b["stats"]["Life"] == 2546  # PoB's own calcs, mainSocketGroup
    assert all(lvl for g in b["groups"] for _, lvl, _ in g) and [n for n, *_ in b["groups"][0]] == b["skills"][0]


def test_wiki_icons_from_recorded_cargo_answer():
    import json
    q = builds.icon_query(["Twin Bow", "Arakaali's Gift", 'x" OR 1=1 --', None])
    assert q.startswith(builds.WIKI_API) and "%22x+OR+1%3D1+--%22" in q  # quotes stripped from untrusted names
    icons = builds.icons(json.loads((FIX / "wiki_icons.json").read_text(encoding="utf-8")))
    assert icons["Twin Bow"] == builds.WIKI_FILE + "2/29/Dualstring_Bow_inventory_icon.png"  # md5 path, verified live  # file named after old base
    assert icons["Arakaali's Gift"].endswith("Arakaali%27s_Gift_inventory_icon.png")  # &#039; unescaped


def test_magic_flask_base_from_wiki_names():  # names verified live on poe2wiki 2026-12-10
    i = dict(rarity="MAGIC", name="Compact Transcendent Life Flask of the Sylvan", base=None)
    assert "Transcendent Life Flask" in builds.icon_names([i]) and "Life Flask" in builds.icon_names([i])
    builds.fill_bases([i], {"Life Flask": "", "Transcendent Life Flask": ""})
    assert i["base"] == "Transcendent Life Flask"  # longest known run wins


@pytest.mark.parametrize("link,raw", [
    ("https://pobb.in/bVP8zkO37UC4", "https://pobb.in/pob/bVP8zkO37UC4"),
    ("pobb.in/bVP8zkO37UC4/", "https://pobb.in/pob/bVP8zkO37UC4"),
    ("https://pastebin.com/AbCd1234", "https://pastebin.com/raw/AbCd1234"),
    ("https://pastebin.com/raw/AbCd1234", "https://pastebin.com/raw/AbCd1234"),
])
def test_link_import_fetches_raw_code(link, raw):
    client = BytesClient(CODE.encode())
    assert builds.import_build(link, client)["source"] == raw and client.urls == [raw]


@pytest.mark.parametrize("text", [
    "", "!!!not base64!!!", "aGVsbG8",                       # empty, bad base64, base64 but not zlib
    code_of(b"<PathOfBuilding><Build/></PathOfBuilding>"),     # PoE1 root
    code_of(b"<PathOfBuilding2"),                              # broken XML
    code_of(b'<!DOCTYPE x [<!ENTITY a "b">]><PathOfBuilding2/>'),
    code_of(b"<PathOfBuilding2>" + b" " * (builds.MAX_XML + 10) + b"</PathOfBuilding2>"),  # zip bomb
    "A" * (builds.MAX_CODE + 1),
    "https://poe.ninja/poe2/builds/x", "https://maxroll.gg/poe2/pob/abc",  # unsupported sites
])
def test_rejects_non_builds(text):
    with pytest.raises(ValueError):
        builds.import_build(text, BytesClient(b""))


def test_poe_ninja_link_says_paste_the_code():
    with pytest.raises(ValueError, match="Import code for Path of Building"):
        builds.import_build("poe.ninja/poe2/builds/standard/character/a/b", BytesClient(b""))


# --- demand signals and build watch ---

def seed_unique(s, league_id, name, prices, listings):
    src = get_source(s, "scout_unique")
    key = f"scout:{name}"
    aid = asset_ids(s, {key: (name, "UniqueJewels", None)})[key]
    insert_rows(s, PriceHistory, [dict(league_id=league_id, asset_id=aid, ts=T0 + timedelta(hours=i), value=p,
                                       reference_currency="exalted", volume=None, listing_count=n,
                                       source_id=src.id, quality_status=QualityStatus.AGGREGATED)
                                  for i, (p, n) in enumerate(zip(prices, listings))])
    s.commit()


def ok(s, source, league_id, at=NOW):
    run(s, source, league_id, lambda: None, lambda src, payload: None, at)


def test_demand_is_price_up_listings_down_in_one_league(session):
    a, b = league(session).id, league(session, "Standard").id
    up = [100.0 + i for i in range(24)]
    seed_unique(session, a, "Arakaali's Gift", up, [200 - 5 * i for i in range(24)])   # demand
    seed_unique(session, a, "Flooded", up, [100 + i for i in range(24)])               # supply grows: no
    seed_unique(session, b, "Arakaali's Gift", up[::-1], [200 - 5 * i for i in range(24)])  # other league
    ok(session, "scout_unique", a)
    rows = signals.demand_signals(session, a, now=NOW)
    assert [(r["name"], r["league_id"]) for r in rows] == [("Arakaali's Gift", a)]
    assert rows[0]["confidence"] == 1.0 and rows[0]["flags"] == []
    assert signals.demand_signals(session, b, now=NOW) == []  # price falls there
    seed_unique(session, a, "Ghostwrithe", up[:6], [50 - i for i in range(6)])  # demand on 6 points only
    few = next(r for r in signals.demand_signals(session, a, now=NOW) if r["name"] == "Ghostwrithe")
    assert few["flags"] == ["FEW_POINTS", "STALE"] and few["confidence"] < 0.25  # 6 points, last 18 h old


def test_build_watch_prices_the_builds_uniques(session):
    a = league(session).id
    seed_unique(session, a, "Arakaali's Gift", [100.0 + i for i in range(24)], [200 - 5 * i for i in range(24)])
    ok(session, "scout_unique", a)
    rows = signals.build_watch(session, a, builds.import_build(CODE, None), now=NOW)
    gift = next(r for r in rows if r["name"] == "Arakaali's Gift")
    assert gift["value"] == 123.0 and gift["demand"] and gift["league_id"] == a
    assert all(r["flags"] == ["NO_PRICE"] and r["value"] is None for r in rows if r is not gift)
    assert signals.build_watch(session, league(session, "Standard").id, dict(uniques=["Arakaali's Gift"]),
                               now=NOW)[0]["flags"] == ["NO_PRICE"]  # priced in another league only


# --- arbitrage ---

CX = "cx:Metadata/Items/Currency/"


def seed_cx(s, league_id, lo, hi, volume=50.0, ts=NOW - timedelta(hours=1)):
    ids = asset_ids(s, {CX + "CurrencyModValues": ("CurrencyModValues", "cx", None),
                        CX + "CurrencyAddModToRare": ("CurrencyAddModToRare", "cx", None)})
    insert_rows(s, CurrencyRate, [dict(league_id=league_id, ts=ts, base_asset_id=ids[CX + "CurrencyModValues"],
                                       quote_asset_id=ids[CX + "CurrencyAddModToRare"], ratio_low=lo, ratio_high=hi,
                                       volume=volume, source_id=get_source(s, "cx_history").id,
                                       quality_status=QualityStatus.HISTORICAL)])
    s.commit()


def seed_ninja(s, league_id, key, value, ts=NOW - timedelta(minutes=30)):
    aid = asset_ids(s, {f"ninja:{key}": (key, "Currency", None)})[f"ninja:{key}"]
    insert_rows(s, PriceHistory, [dict(league_id=league_id, asset_id=aid, ts=ts, value=value,
                                       reference_currency="divine", volume=1000.0, listing_count=None,
                                       source_id=get_source(s, "ninja_exchange").id,
                                       quality_status=QualityStatus.AGGREGATED)])
    s.commit()


def test_arbitrage_cx_vs_ninja_same_league(session):
    a = league(session).id
    seed_cx(session, a, 400, 420)            # 1 divine -> 400..420 exalted on CX, mid 410
    seed_ninja(session, a, "exalted", 0.0025)  # ninja: 1 exalted = 0.0025 divine -> 400 exalted per divine
    assert signals.arbitrage(session, a, now=NOW)[0]["confidence"] < 0.5  # sources never collected: UNAVAILABLE
    ok(session, "cx_history", None)
    ok(session, "ninja_exchange", a)
    [r] = signals.arbitrage(session, a, now=NOW)
    assert (r["league_id"], r["ninja_base"], r["ninja_quote"], r["cx_mid"], r["ninja_implied"], r["edge_pct"]) \
        == (a, "divine", "exalted", 410.0, 400.0, 2.5)
    assert (r["confidence"], r["flags"]) == (1.0, [])
    seed_cx(session, a, 300, 500, ts=NOW - timedelta(minutes=10))  # newest row: wide spread
    [w] = signals.arbitrage(session, a, now=NOW)
    assert (w["flags"], w["confidence"]) == (["WIDE_SPREAD"], 0.5)
    b = league(session, "Standard").id
    seed_cx(session, b, 400, 420, volume=2)  # window volume summed: 2 < LOW_VOLUME
    seed_ninja(session, b, "exalted", 0.0025)
    ok(session, "ninja_exchange", b)
    [t] = signals.arbitrage(session, b, now=NOW)
    assert (t["flags"], t["confidence"]) == (["LOW_VOLUME"], 0.7)


def test_arbitrage_never_compares_across_leagues(session):
    """Acceptance: league A's CX ratio is only ever set against league A's poe.ninja values."""
    a, b = league(session).id, league(session, "Standard").id
    ok(session, "cx_history", None)
    ok(session, "ninja_exchange", b)
    seed_cx(session, a, 400, 420)
    seed_cx(session, b, 400, 420)
    seed_ninja(session, b, "exalted", 0.001)  # ninja priced in B only (B implies 1000 exalted / divine)
    assert signals.arbitrage(session, a, now=NOW) == []  # A has no ninja price: B's must not fill in
    [rb] = signals.arbitrage(session, b, now=NOW)
    assert (rb["league_id"], rb["ninja_implied"], rb["edge_pct"]) == (b, 1000.0, -59.0)
    seed_ninja(session, a, "exalted", 0.0025)
    [ra] = signals.arbitrage(session, a, now=NOW)
    assert (ra["league_id"], ra["ninja_implied"]) == (a, 400.0)  # A's own value, not B's 1000
    assert signals.arbitrage(session, league(session, "Hardcore").id, now=NOW) == []  # no data there


def test_confidence_caps():
    assert signals.confidence(0.9, FRESH, False, []) == dict(confidence=0.9, flags=[])
    assert signals.confidence(0.9, FRESH, True, []) == dict(confidence=0.5, flags=["ESTIMATED"])
    assert signals.confidence(1.0, UNAVAILABLE, False, [])["confidence"] == 0.25


def test_demand_spikes_flags_jump_over_baseline_median_only(session):
    a = league(session).id
    for h, v in ((30, 10), (20, 10), (10, 10), (1, 13)):  # median 10, latest 13 -> +30%
        seed_ninja(session, a, "chaos", v, ts=NOW - timedelta(hours=h))
        seed_ninja(session, a, "exalted", 1, ts=NOW - timedelta(hours=h))  # flat: not a spike
    spikes = signals.demand_spikes(session, a, now=NOW)
    assert [(d["name"], d["change_pct"], d["league_id"]) for d in spikes] == [("chaos", 30.0, a)]
