"""On-demand trade2 listings for one item name: price, seller, ready-made whisper text.

Read-only lookup for the user to act on by hand (D-001): no trade execution, no login, no POESESSID.
Endpoints and response shape were verified live on 2026-12-03 (tests/fixtures/trade2_*.json, anonymized).
"""
from urllib.parse import quote

from poe2_lightning.http import SourceError

SEARCH = "https://www.pathofexile.com/api/trade2/search/poe2/{}"
FETCH = "https://www.pathofexile.com/api/trade2/fetch/{}?query={}"
SITE = "https://www.pathofexile.com/trade2/search/poe2/{}/{}"  # page URL UNVERIFIED: Cloudflare bot check blocks automated browsers
MAX_LISTINGS = 10  # trade2 fetch takes at most 10 ids per call


def listings(client, league: str, name: str, unique: bool = True, online: bool = True,
             max_price: float | None = None, currency: str | None = None) -> dict:
    """Cheapest listings for an item in one league -> {total, url, live, listings: [...]}.

    trade2 matches uniques by `name` and everything else by base `type` (a `name` query for a non-unique is a 400).
    `max_price` adds a price ceiling so the saved search (and its live view) only shows underpriced listings.
    Price filter verified live 2026-12-09 (Standard, Bramblejack: 163 listings uncapped, 60 at max 5 exalted).
    UNVERIFIED: the `/live` page itself (behind Cloudflare; open it once by hand).
    """
    q: dict = {"query": {"status": {"option": "online" if online else "any"}, "name" if unique else "type": name},
               "sort": {"price": "asc"}}
    if max_price is not None:
        q["query"]["filters"] = {"trade_filters": {"filters": {"price": {"max": max_price, "option": currency}}}}
    try:
        r = client.get_json(SEARCH.format(quote(league)), q)
        ids, rows = r.get("result", [])[:MAX_LISTINGS], []
        for x in client.get_json(FETCH.format(",".join(ids), r["id"]))["result"] if ids else []:
            if not x:  # fetch returns null for listings removed since the search
                continue
            lst, price = x["listing"], x["listing"].get("price") or {}
            rows.append(dict(price=price.get("amount"), currency=price.get("currency"),
                             seller=lst["account"]["name"], indexed=lst["indexed"], whisper=lst.get("whisper", "")))
        url = SITE.format(quote(league), r["id"])
        return dict(total=r.get("total", 0), url=url, live=url + "/live", listings=rows)
    except (KeyError, TypeError) as e:
        raise SourceError(f"unexpected trade2 response: {e!r}") from e
