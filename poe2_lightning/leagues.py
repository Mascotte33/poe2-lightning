"""League Registry (docs/ARCHITECTURE.md §3) and league-scoped queries (D-004)."""

from datetime import UTC, datetime

from pydantic import BaseModel
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from poe2_lightning.config import settings
from poe2_lightning.models import League, LeagueStatus

PERMANENT = {"Standard", "Hardcore"}


class _ApiLeague(BaseModel):
    id: str
    realm: str


class _ApiLeagues(BaseModel):
    """Shape of GET pathofexile.com/api/trade2/data/leagues (recorded in tests/fixtures/trade2_leagues.json)."""

    result: list[_ApiLeague]


def sync_leagues(session: Session, payload: dict, now: datetime | None = None) -> tuple[list[str], list[str]]:
    """Upsert leagues from a trade2 leagues payload. Unlisted leagues become ended, never deleted.

    Returns (new league names, newly ended league names). Commits.
    """
    now = now or datetime.now(UTC)
    listed = [lg.id for lg in _ApiLeagues.model_validate(payload).result if lg.realm == "poe2"]
    if not listed:  # an empty list is an outage, not every league ending at once
        raise ValueError("trade2 leagues list has no poe2 leagues")
    known = {lg.name: lg for lg in session.scalars(select(League))}
    new = []
    for name in listed:  # API order, so on a first sync lower id = listed earlier
        lg = known.get(name)
        if lg is None:
            # The API gives no flags; the list holds only public leagues and names HC leagues "HC <name>".
            session.add(League(name=name, realm="poe2", is_hardcore=name == "Hardcore" or name.startswith("HC "),
                               is_permanent=name in PERMANENT, is_private=False, first_seen=now, last_seen=now))
            new.append(name)
        else:
            lg.status, lg.last_seen = LeagueStatus.ACTIVE, now
    ended = [lg.name for lg in known.values() if lg.name not in listed and lg.status == LeagueStatus.ACTIVE
             and not lg.is_private]  # private leagues are never in the public list
    for name in ended:
        known[name].status = LeagueStatus.ENDED
    session.commit()
    return new, ended


class _NinjaLeague(BaseModel):
    name: str
    hardcore: bool
    isPrivate: bool


class _NinjaIndex(BaseModel):
    """Shape of GET poe.ninja/poe2/api/data/index-state (recorded in tests/fixtures/ninja_index_state.json)."""

    oldEconomyLeagues: list[_NinjaLeague]


def sync_past_leagues(session: Session, payload: dict, now: datetime | None = None) -> list[str]:
    """Register poe.ninja's past economy leagues as ended leagues (historical prices). Returns their names. Commits.

    A known league keeps its row and status: trade2 stays the authority on what is active.
    """
    now = now or datetime.now(UTC)
    past = [lg for lg in _NinjaIndex.model_validate(payload).oldEconomyLeagues if not lg.isPrivate]
    known = set(session.scalars(select(League.name)))
    session.add_all(League(name=lg.name, realm="poe2", is_hardcore=lg.hardcore, is_permanent=False, is_private=False,
                           status=LeagueStatus.ENDED, first_seen=now, last_seen=now)
                    for lg in past if lg.name not in known)
    session.commit()
    return [lg.name for lg in past]


def fetch_past_leagues(session: Session, client, now: datetime | None = None):
    """Fetch poe.ninja's league index and sync its past leagues. Failures are recorded, not raised (None)."""
    from poe2_lightning.ingest import SOURCES, run

    return run(session, "ninja_leagues", None, lambda: client.get_json(SOURCES["ninja_leagues"][1]),
               lambda src, payload: sync_past_leagues(session, payload, now), now)


def default_league(session: Session) -> League | None:
    """POE2L_DEFAULT_LEAGUE if it names an active league, else the newest active, softcore, non-permanent, public
    league (GLOSSARY: Default league). Leagues first seen in the same sync tie; the first GGG lists wins."""
    if settings.default_league and (pinned := session.scalars(select(League).where(
            League.name == settings.default_league, League.status == LeagueStatus.ACTIVE)).first()):
        return pinned
    return session.scalars(
        select(League)
        .where(League.status == LeagueStatus.ACTIVE, ~League.is_hardcore, ~League.is_permanent, ~League.is_private)
        .order_by(League.first_seen.desc(), League.id)
    ).first()


def league_select(model, league_id: int) -> Select:
    """SELECT on a league-dependent table, always filtered to one league. Use it for every read of those tables."""
    col = model.__table__.c.get("league_id")
    if col is None or col.nullable:
        raise TypeError(f"{model.__name__} is not a league-dependent table")
    if type(league_id) is not int:
        raise TypeError("league_id must be an int")
    return select(model).where(col == league_id)


def fetch_leagues(session: Session, client, now: datetime | None = None):
    """Fetch the trade2 leagues list and sync it. Failures are recorded on the source, not raised (None)."""
    from poe2_lightning.ingest import SOURCES, run

    return run(session, "trade2_leagues", None, lambda: client.get_json(SOURCES["trade2_leagues"][1]),
               lambda src, payload: sync_leagues(session, payload, now), now)
