"""Build value in one league (market prices + the build's own ESTIMATED rare prices) and saved builds."""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from poe2_lightning import market, portfolio
from poe2_lightning.leagues import league_select
from poe2_lightning.models import Asset, SavedBuild


def all_prices(session: Session, league_id: int) -> dict:
    """Latest price of every priced item (not raw CX pairs) in one league, by name."""
    out, off = {}, 0
    while page := market.market_snapshot(session, league_id, limit=market.MAX_PAGE, offset=off):
        out.update({r["name"]: r for r in page if r["category"] != "cx"})
        off += market.MAX_PAGE
    return out


def items(build: dict) -> list[tuple]:
    """Distinct (name, base, rarity) of a build's named items, in build order."""
    return list(dict.fromkeys((i["name"], i["base"], i["rarity"]) for i in build["items"] if i["name"]))


def total(names, prices, est, divine, per_cur):
    """(divine total, how many of the counted items are ESTIMATED, names left out for lack of a price)."""
    t, n_est, missing = 0.0, 0, []
    for n, _, _ in names:
        p, x = prices.get(n), est.get(n)
        if p:
            d = (divine.get(p["asset_id"]) or {}).get("divine")
        else:
            d = x and x["price"] and per_cur.get(x["currency"]) and x["price"] * per_cur[x["currency"]]
        if d:
            t, n_est = t + d, n_est + (not p)
        else:
            missing.append(n)
    return t, n_est, missing


def value(session: Session, league_id: int, build: dict, prices: dict | None = None, now=None):
    """total() of a build in one league, with its divine and per-currency rates looked up here."""
    prices = all_prices(session, league_id) if prices is None else prices
    est = build.get("est", {}).get(str(league_id), {})  # JSON keys are strings
    refs = {x["currency"] for x in est.values() if x}
    divine = portfolio.divine_rates(session, league_id, now)
    per_cur = {k.removeprefix("ninja:"): divine[a]["divine"] for k, a in session.execute(
        select(Asset.source_key, Asset.id).where(Asset.source_key.in_([f"ninja:{c}" for c in refs]))) if a in divine}
    return total(items(build), prices, est, divine, per_cur)


def saved(session: Session, league_id: int) -> list[SavedBuild]:
    return list(session.scalars(league_select(SavedBuild, league_id).order_by(SavedBuild.name)))


def save(session: Session, league_id: int, name: str, build: dict, budget: float | None) -> SavedBuild:
    """Add or overwrite the saved build with this name in one league. Only this league's estimates are kept."""
    name = name.strip()[:100]
    if not name:
        raise ValueError("name the build")
    data = {**build, "est": {str(league_id): build.get("est", {}).get(str(league_id), {})}}
    b = session.scalar(league_select(SavedBuild, league_id).where(SavedBuild.name == name))
    b = b or SavedBuild(league_id=league_id, name=name, created_at=datetime.now(UTC))
    b.data, b.budget = data, budget or None
    session.add(b)
    session.commit()
    return b


def delete(session: Session, league_id: int, build_id: int) -> None:
    """Delete one saved build and its alert history (FK cascade)."""
    b = session.scalar(league_select(SavedBuild, league_id).where(SavedBuild.id == build_id))
    if b is not None:
        session.delete(b)
        session.commit()
