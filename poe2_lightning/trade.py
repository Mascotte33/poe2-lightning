"""On-demand trade2 listings for one item name: price, seller, ready-made whisper text.

Read-only lookup for the user to act on by hand (D-001): no trade execution, no login, no POESESSID.
Endpoints and response shape were verified live on 2026-12-03 (tests/fixtures/trade2_*.json, anonymized).
"""
from urllib.parse import quote

from poe2_lightning.http import SourceError

SEARCH = "https://www.pathofexile.com/api/trade2/search/poe2/{}"
FETCH = "https://www.pathofexile.com/api/trade2/fetch/{}?query={}"
SITE = "https://www.pathofexile.com/trade2/search/poe2/{}/{}"  # UNVERIFIED: the page sits behind a browser check
MAX_LISTINGS = 10  # trade2 fetch takes at most 10 ids per call


def listings(client, league: str, name: str, unique: bool = True, online: bool = True) -> dict:
    """Cheapest listings for an item in one league -> {total, url, listings: [...]}.

    trade2 matches uniques by `name` and everything else by base `type` (a `name` query for a non-unique is a 400).
    """
    q = {"query": {"status": {"option": "online" if online else "any"}, "name" if unique else "type": name},
         "sort": {"price": "asc"}}
    try:
        r = client.get_json(SEARCH.format(quote(league)), q)
        ids, rows = r.get("result", [])[:MAX_LISTINGS], []
        for x in client.get_json(FETCH.format(",".join(ids), r["id"]))["result"] if ids else []:
            if not x:  # fetch returns null for listings removed since the search
                continue
            lst, price = x["listing"], x["listing"].get("price") or {}
            rows.append(dict(price=price.get("amount"), currency=price.get("currency"),
                             seller=lst["account"]["name"], indexed=lst["indexed"], whisper=lst.get("whisper", "")))
        return dict(total=r.get("total", 0), url=SITE.format(quote(league), r["id"]), listings=rows)
    except (KeyError, TypeError) as e:
        raise SourceError(f"unexpected trade2 response: {e!r}") from e
