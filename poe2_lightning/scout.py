"""poe2scout collector: unique item prices (divine) and icons per league -> PriceHistory (AGGREGATED).

poe.ninja publishes no PoE2 unique data, so uniques come from api.poe2scout.com.
"""

from datetime import UTC, datetime
from urllib.parse import quote, urlencode

from pydantic import BaseModel

from poe2_lightning.http import SourceError
from poe2_lightning.ingest import SOURCES, asset_ids, insert_rows, new_snapshot, run
from poe2_lightning.models import League, PriceHistory, QualityStatus
from poe2_lightning.ninja import _fill

# poe2scout unique category -> our category name
UNIQUE_TYPES = {"weapon": "UniqueWeapons", "armour": "UniqueArmours", "accessory": "UniqueAccessories",
                "flask": "UniqueFlasks", "jewel": "UniqueJewels", "map": "PrecursorTablets",
                "sanctum": "UniqueSanctumRelics"}
PER_PAGE = 250  # API maximum
MAX_PAGES = 20


class _Item(BaseModel):
    UniqueItemId: int
    Name: str
    IconUrl: str | None = None
    CurrentPrice: float | None = None
    CurrentQuantity: int | None = None


class _Page(BaseModel):
    Pages: int
    Items: list[_Item]


def collect_unique(session, client, league: League, category: str, now: datetime | None = None) -> int | None:
    """One poe2scout unique category for one league. Returns rows inserted, or None if the source failed."""
    now = now or datetime.now(UTC)
    ts = now.replace(minute=0, second=0, microsecond=0)
    type_ = UNIQUE_TYPES[category]
    base = SOURCES["scout_unique"][1].format(league=quote(league.name))

    def fetch():
        items, page, pages = [], 1, 1
        while page <= min(pages, MAX_PAGES):
            q = urlencode({"category": category, "perPage": PER_PAGE, "page": page, "referenceCurrency": "divine"})
            data = _Page.model_validate(client.get_json(f"{base}?{q}"))
            items += [i.model_dump() for i in data.Items]
            pages, page = data.Pages, page + 1
        return {"Items": items}

    icons = {}

    def ingest(src, payload):
        lines = [i for i in (_Item.model_validate(x) for x in payload["Items"]) if i.CurrentPrice is not None]
        if not lines:
            raise SourceError(f"scout_unique {category}: no data for league {league.name!r}")
        icons.update({f"scout:{i.UniqueItemId}": i.IconUrl for i in lines if i.IconUrl})
        assets = {f"scout:{i.UniqueItemId}": (i.Name, type_, None) for i in lines}
        if not new_snapshot(session, src, league.id, ts, payload, len(lines), {"type": type_}):
            return 0
        ids = asset_ids(session, assets)
        return insert_rows(session, PriceHistory, [
            dict(league_id=league.id, asset_id=ids[f"scout:{i.UniqueItemId}"], ts=ts, value=i.CurrentPrice,
                 reference_currency="divine", volume=None, listing_count=i.CurrentQuantity, source_id=src.id,
                 quality_status=QualityStatus.AGGREGATED) for i in lines])

    n = run(session, "scout_unique", league.id, fetch, ingest, now)
    _fill(session, "icon_url", icons)
    return n
