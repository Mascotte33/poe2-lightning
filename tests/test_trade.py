"""trade2 listings lookup on anonymized recorded responses (no live calls)."""
import pytest
from test_collectors import FakeClient, fixture  # noqa: F401

from poe2_lightning import trade
from poe2_lightning.http import SourceError


def test_listings_search_then_fetch():
    search = fixture("trade2_search.json")
    c = FakeClient({"trade2/search/poe2/Forbidden%20Rites": search, "trade2/fetch/": fixture("trade2_fetch.json")})
    r = trade.listings(c, "Forbidden Rites", "Voices")
    assert c.bodies[0]["query"] == {"status": {"option": "online"}, "name": "Voices"}
    assert c.urls[1].endswith(",".join(search["result"]) + "?query=" + search["id"])
    assert r["total"] == 92 and r["url"].endswith("/Forbidden%20Rites/" + search["id"])
    assert r["listings"] == [dict(price=1500, currency="divine", seller="SellerAccount#0000",
                                  indexed="2026-12-03T17:18:53Z",
                                  whisper=fixture("trade2_fetch.json")["result"][0]["listing"]["whisper"])]


def test_max_price_filter_and_live_url():
    c = FakeClient({"trade2/search/": {"id": "q1", "result": [], "total": 0}})
    r = trade.listings(c, "L", "Voices", max_price=70, currency="divine")
    assert c.bodies[0]["query"]["filters"] == {"trade_filters": {"filters": {"price": {"max": 70, "option": "divine"}}}}
    assert r["live"] == r["url"] + "/live" and r["url"].endswith("/L/q1")
    trade.listings(c, "L", "Voices")
    assert "filters" not in c.bodies[1]["query"]


def test_no_results_skips_fetch_and_bad_shape_raises():
    c = FakeClient({"trade2/search/": {"id": "q", "result": [], "total": 0}})
    assert trade.listings(c, "L", "Nothing", unique=False)["listings"] == [] and len(c.urls) == 1
    assert c.bodies[0]["query"]["type"] == "Nothing" and "name" not in c.bodies[0]["query"]  # non-unique: by base type
    with pytest.raises(SourceError):
        trade.listings(FakeClient({"trade2/search/": {"result": ["a"]}}), "L", "X")


def test_rare_mods_become_stat_filters():
    from test_phase6 import CODE

    from poe2_lightning import builds
    ids = trade.stat_ids(fixture("trade2_stats.json"))
    gyre = next(i for i in builds.import_build(CODE, None)["items"] if i["name"] == "Foe Gyre")
    assert gyre["mods"][0] == ("implicit", "+9% to all Elemental Resistances")
    filters, missed = trade.match_mods(gyre["mods"] + (("explicit", "Nothing like this"),), ids)
    assert {"id": "explicit.stat_3299347043", "value": {"min": 72}} in filters  # +90 to maximum Life, 80% of the roll
    assert {"id": "explicit.stat_1573130764", "value": {"min": 12}} in filters  # Adds 12 to 20: mean 16
    assert missed == ["Nothing like this"]
    c = FakeClient({"trade2/search/": {"id": "q", "result": [], "total": 0}})
    trade.listings(c, "L", "Prismatic Ring", unique=False, stats=filters[:2])
    assert c.bodies[0]["query"]["stats"] == [{"type": "and", "filters": filters[:2]}]


def test_links_only_search_skips_fetch():
    c = FakeClient({"trade2/search/": {"id": "q", "result": ["a", "b"], "total": 2}})
    r = trade.listings(c, "L", "Voices", fetch=False)
    assert len(c.urls) == 1 and r["total"] == 2 and r["listings"] == [] and r["url"].endswith("/L/q")
