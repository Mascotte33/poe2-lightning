"""On-demand trade2 listings for one item name: price, seller, ready-made whisper text.

Read-only lookup for the user to act on by hand (D-001): no trade execution, no login, no POESESSID.
Endpoints and response shape were verified live on 2026-12-03 (tests/fixtures/trade2_*.json, anonymized).
"""
import re
from urllib.parse import quote

from poe2_lightning.http import SourceError

SEARCH = "https://www.pathofexile.com/api/trade2/search/poe2/{}"
FETCH = "https://www.pathofexile.com/api/trade2/fetch/{}?query={}"
SITE = "https://www.pathofexile.com/trade2/search/poe2/{}/{}"  # opened by hand 2026-12-09: id is a gzip+base64 query
MAX_LISTINGS = 10  # trade2 fetch takes at most 10 ids per call
STATS = "https://www.pathofexile.com/api/trade2/data/stats"  # verified live 2026-12-09
ROLL_PCT = 0.8  # a mod filter asks for at least 80% of the build's roll
NUM = re.compile(r"[+-]?\d+(?:\.\d+)?")


def stat_ids(data: dict) -> dict:
    """trade2 stats data -> {(group, text): id}; the first entry wins when a group repeats a text."""
    out: dict = {}
    for g in data.get("result", []):
        for e in g.get("entries", []):
            out.setdefault((g["id"], e["text"]), e["id"])
    return out


def match_mods(mods, ids: dict) -> tuple[list, list]:
    """Build mods ((kind, text), ...) -> (trade2 stat filters, mod texts with no trade2 stat).

    ponytail: exact text match with numbers as '#'; mods trade2 words differently stay unmatched (shown to the user).
    Ranges ('Adds 12 to 20') use the mean, as trade2 does.
    """
    filters, missed = [], []
    for kind, text in mods:
        nums = [float(n) for n in NUM.findall(text)]
        sid = ids.get((kind, NUM.sub("#", text)))
        if not sid:
            missed.append(text)
            continue
        f: dict = {"id": sid}
        if nums:
            f["value"] = {"min": int(ROLL_PCT * sum(nums) / len(nums))}  # rolls are whole numbers
        filters.append(f)
    return filters, missed


def listings(client, league: str, name: str, unique: bool = True, online: bool = True,
             max_price: float | None = None, currency: str | None = None, stats: list | None = None,
             fetch: bool = True) -> dict:
    """Cheapest listings for an item in one league -> {total, url, live, listings: [...]}.

    trade2 matches uniques by `name` and everything else by base `type` (a `name` query for a non-unique is a 400).
    `max_price` adds a price ceiling so the saved search (and its live view) only shows underpriced listings.
    `stats` are trade2 stat filters from match_mods (all must match; verified live 2026-12-09:
    Prismatic Ring on Standard, 6765 listings by base type, 139 with life + cold resistance filters).
    Price filter verified live 2026-12-09 (Standard, Bramblejack: 163 listings uncapped, 60 at max 5 exalted).
    The `/live` page was opened by hand 2026-12-09 and starts the official live search.
    `fetch=False` skips the listings call (one request instead of two) when only links and total are needed.
    """
    q: dict = {"query": {"status": {"option": "online" if online else "any"}, "name" if unique else "type": name},
               "sort": {"price": "asc"}}
    if max_price is not None:
        q["query"]["filters"] = {"trade_filters": {"filters": {"price": {"max": max_price, "option": currency}}}}
    if stats:
        q["query"]["stats"] = [{"type": "and", "filters": stats}]
    try:
        r = client.get_json(SEARCH.format(quote(league)), q)
        ids, rows = r.get("result", [])[:MAX_LISTINGS] if fetch else [], []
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
