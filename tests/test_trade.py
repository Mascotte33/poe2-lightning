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


def test_no_results_skips_fetch_and_bad_shape_raises():
    c = FakeClient({"trade2/search/": {"id": "q", "result": [], "total": 0}})
    assert trade.listings(c, "L", "Nothing", unique=False)["listings"] == [] and len(c.urls) == 1
    assert c.bodies[0]["query"]["type"] == "Nothing" and "name" not in c.bodies[0]["query"]  # non-unique: by base type
    with pytest.raises(SourceError):
        trade.listings(FakeClient({"trade2/search/": {"result": ["a"]}}), "L", "X")
