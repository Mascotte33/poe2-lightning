"""poe.ninja collectors: exchange overviews and unique item overviews -> PriceHistory (AGGREGATED)."""

from datetime import UTC, datetime
from pathlib import PurePosixPath
from urllib.parse import urlencode

from pydantic import BaseModel
from sqlalchemy import select

from poe2_lightning.http import SourceError
from poe2_lightning.ingest import SOURCES, asset_ids, insert_rows, new_snapshot, run
from poe2_lightning.models import Asset, League, PriceHistory, QualityStatus

EXCHANGE_TYPES = ["Currency", "Fragments", "Abyss", "Breach", "Delirium", "Essences", "Expedition", "Idols",
                  "LineageSupportGems", "Omens", "Ritual", "Runes", "SoulCores", "UncutGems"]
UNIQUE_TYPES = ["UniqueWeapons", "UniqueArmours", "UniqueAccessories", "UniqueFlasks", "UniqueCharms",
                "UniqueJewels", "UniqueSanctumRelics", "UniqueTablets", "PrecursorTablets"]


class _Core(BaseModel):
    primary: str  # currency the values are in (divine for live leagues)


class _ExItem(BaseModel):
    id: str
    name: str
    detailsId: str | None = None
    image: str | None = None


class _ExLine(BaseModel):
    id: str
    primaryValue: float
    volumePrimaryValue: float | None = None


class _Exchange(BaseModel):
    core: _Core
    lines: list[_ExLine]
    items: list[_ExItem]


class _UniqueLine(BaseModel):
    detailsId: str
    name: str
    primaryValue: float
    listingCount: int | None = None


class _Unique(BaseModel):
    core: _Core
    lines: list[_UniqueLine]


def _collect(session, client, source, league: League, type_, now, model, to_rows):
    now = now or datetime.now(UTC)
    ts = now.replace(minute=0, second=0, microsecond=0)  # poe.ninja updates ~hourly: one row per asset per hour
    url = SOURCES[source][1] + "?" + urlencode({"league": league.name, "type": type_})

    def ingest(src, payload):
        # unknown league / type: 200 with empty lines (and sometimes no core) -> clean "no data", not a ValidationError
        if isinstance(payload, dict) and payload.get("lines") == []:
            raise SourceError(f"{source} {type_}: no data for league {league.name!r}")
        data = model.model_validate(payload)
        if not new_snapshot(session, src, league.id, ts, payload, len(data.lines), {"type": type_}):
            return 0
        assets, values = to_rows(data)
        ids = asset_ids(session, assets)
        return insert_rows(session, PriceHistory, [
            dict(league_id=league.id, asset_id=ids[key], ts=ts, value=value, reference_currency=data.core.primary,
                 volume=volume, listing_count=listings, source_id=src.id, quality_status=QualityStatus.AGGREGATED)
            for key, value, volume, listings in values])

    return run(session, source, league.id, lambda: client.get_json(url), ingest, now)


def collect_exchange(session, client, league: League, type_: str, now: datetime | None = None) -> int | None:
    """One exchange category for one league. Returns rows inserted, or None if the source failed."""
    twins = {}

    def to_rows(data):
        items = {i.id: i for i in data.items}
        twins.update({f"ninja:{i.id}": PurePosixPath(i.image).stem for i in data.items if i.image})
        assets = {f"ninja:{ln.id}": (items[ln.id].name if ln.id in items else ln.id, type_,
                                     items[ln.id].detailsId if ln.id in items else None) for ln in data.lines}
        return assets, [(f"ninja:{ln.id}", ln.primaryValue, ln.volumePrimaryValue, None) for ln in data.lines]
    n = _collect(session, client, "ninja_exchange", league, type_, now, _Exchange, to_rows)
    if twins:  # the image file name is the CX path basename: signals.cx_to_ninja pairs the two on it
        for a in session.scalars(select(Asset).where(Asset.source_key.in_(twins), Asset.cx_name.is_(None))):
            a.cx_name = twins[a.source_key]
        session.commit()
    return n


def collect_unique(session, client, league: League, type_: str, now: datetime | None = None) -> int | None:
    """One unique item category for one league. Returns rows inserted, or None if the source failed."""
    def to_rows(data):
        assets = {f"ninja:{ln.detailsId}": (ln.name, type_, ln.detailsId) for ln in data.lines}
        return assets, [(f"ninja:{ln.detailsId}", ln.primaryValue, None, ln.listingCount) for ln in data.lines]
    return _collect(session, client, "ninja_unique", league, type_, now, _Unique, to_rows)
