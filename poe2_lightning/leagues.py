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
