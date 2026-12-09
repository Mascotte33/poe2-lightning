"""Watchlist price alerts: evaluate thresholds, dedupe within cooldown, deliver to an optional Discord webhook.

Status DELIVERED is set only after the webhook answers 2xx. The webhook URL is never logged, stored or shown.
"""
import json
import logging
import urllib.request
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from poe2_lightning import budget, market, portfolio
from poe2_lightning.config import USER_AGENT, settings
from poe2_lightning.ingest import _utc
from poe2_lightning.leagues import league_select
from poe2_lightning.models import Alert, AlertStatus, Asset, League, SavedBuild, Watchlist

log = logging.getLogger("poe2_lightning.alerts")
MAX_ATTEMPTS = 5
BACKOFF_S = 300  # retry n waits BACKOFF_S * 2**(n-1): 5, 10, 20, 40 min


def _cx_price(session, league_id, asset_id, now):
    """No poe.ninja line: the asset's Divine value from this league's CX pairs (portfolio.divine_rates), else None."""
    r = portfolio.divine_rates(session, league_id, now).get(asset_id)
    if r is None:
        return None
    status = ("ESTIMATED " if r["estimated"] else "") + r["status"]
    return dict(value=r["divine"], name=session.get(Asset, asset_id).name, reference_currency="divine",
                status=status, source=r["source"], when="")


def evaluate(session: Session, league_id: int, now: datetime | None = None) -> int:
    """Create alerts for enabled watches whose latest price crossed a threshold. Returns alerts created."""
    now, made = now or datetime.now(UTC), 0
    for w in session.scalars(league_select(Watchlist, league_id).where(Watchlist.enabled)):
        rows = market.price_history(session, league_id, w.asset_id, limit=1, now=now)
        p = rows and {**rows[0], "when": f", {_utc(rows[0]['ts']):%Y-%m-%d %H:%M} UTC"}
        p = p or _cx_price(session, league_id, w.asset_id, now)
        if p is None:
            continue
        for cond, limit, hit in (("above", w.above, lambda v, x: v >= x), ("below", w.below, lambda v, x: v <= x)):
            if limit is None or not hit(p["value"], limit):
                continue
            key = f"{w.id}:{cond}"
            recent = session.scalar(league_select(Alert, league_id).where(
                Alert.dedupe_key == key, Alert.created_at >= now - timedelta(seconds=w.cooldown_s)).limit(1))
            if recent is not None:
                continue
            session.add(Alert(league_id=league_id, watch_id=w.id, dedupe_key=key, created_at=now, priority=w.priority,
                              message=f"{p['name']}: {p['value']:g} {p['reference_currency']} is {cond} {limit:g} "
                                      f"[{p['status']}, {p['source']}{p['when']}]"))
            made += 1
    return made + _budgets(session, league_id, now)


def _budgets(session, league_id, now, cooldown_s=3600):
    """Alert when a saved build's total is at or below its budget. Needs every item priced: a partial total would
    always look cheap. Rare prices are the ESTIMATED ones stored when the build was saved."""
    made, prices = 0, None
    for b in session.scalars(league_select(SavedBuild, league_id).where(SavedBuild.budget.is_not(None))):
        prices = budget.all_prices(session, league_id) if prices is None else prices
        total, n_est, missing = budget.value(session, league_id, b.data, prices, now)
        key = f"build{b.id}:below"
        if missing or total > b.budget or session.scalar(league_select(Alert, league_id).where(
                Alert.dedupe_key == key, Alert.created_at >= now - timedelta(seconds=cooldown_s)).limit(1)):
            continue
        session.add(Alert(league_id=league_id, build_id=b.id, dedupe_key=key, created_at=now, priority=2,
                          message=f"Build {b.name}: {total:.3g} divine is below budget {b.budget:g}"
                                  + (f" [{n_est} items ESTIMATED]" if n_est else "")))
        made += 1
    session.commit()
    return made


def post_discord(url: str, content: str, opener=urllib.request.urlopen) -> int:
    """POST one message; returns the HTTP status. Raises on network errors / non-2xx (urllib raises HTTPError)."""
    req = urllib.request.Request(url, data=json.dumps({"content": content[:1900]}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    with opener(req, timeout=15) as resp:
        return resp.status


def deliver(session: Session, league_id: int, send=post_discord, webhook: str | None = None,
            now: datetime | None = None) -> int:
    """Send pending alerts (high priority first), retrying with exponential backoff. Returns alerts delivered."""
    now, done = now or datetime.now(UTC), 0
    webhook = settings.discord_webhook_url.get_secret_value() if webhook is None else webhook
    league = session.get(League, league_id)
    q = (league_select(Alert, league_id).where(Alert.status == AlertStatus.PENDING)
         .order_by(Alert.priority, Alert.created_at))
    for a in session.scalars(q):
        if not webhook:
            a.status = AlertStatus.LOCAL  # dashboard only; never DELIVERED
            continue
        if a.last_attempt and now < _utc(a.last_attempt) + timedelta(seconds=BACKOFF_S * 2 ** (a.attempts - 1)):
            continue  # backing off after a failed attempt
        a.attempts, a.last_attempt = a.attempts + 1, now
        try:
            status = send(webhook, f"[{league.name}] P{a.priority} {a.message}")
            ok = 200 <= status < 300
            err = None if ok else f"HTTP {status}"
        except Exception as e:  # noqa: BLE001 - any failure is a failed attempt
            ok, err = False, f"{type(e).__name__} {getattr(e, 'code', '')}".strip()  # no message: may echo the URL
        if ok:
            a.status, a.delivered_at, a.last_error = AlertStatus.DELIVERED, now, None
            done += 1
        else:
            a.last_error = err
            a.status = AlertStatus.FAILED if a.attempts >= MAX_ATTEMPTS else AlertStatus.PENDING
            log.warning("alert %s delivery failed (%s), attempt %d/%d", a.id, err, a.attempts, MAX_ATTEMPTS)
    session.commit()
    return done


def history(session: Session, league_id: int, limit: int = 200) -> list[dict]:
    q = (league_select(Alert, league_id).order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit))
    return [dict(created_at=a.created_at, priority=a.priority, message=a.message, status=a.status.value,
                 attempts=a.attempts, delivered_at=a.delivered_at, last_error=a.last_error)
            for a in session.scalars(q)]


def watches(session: Session, league_id: int) -> list[tuple[Watchlist, Asset]]:
    q = league_select(Watchlist, league_id).join(Asset, Asset.id == Watchlist.asset_id).add_columns(Asset)
    return [tuple(r) for r in session.execute(q.order_by(Asset.name))]


def set_watch(session: Session, league_id: int, asset_id: int, above: float | None, below: float | None,
              priority: int = 2, cooldown_s: int = 3600, enabled: bool = True) -> Watchlist:
    """Add or update the watch for one asset in one league."""
    if above is None and below is None:
        raise ValueError("set at least one threshold")
    if priority not in (1, 2, 3) or cooldown_s < 0:
        raise ValueError("priority must be 1..3 and cooldown >= 0")
    w = session.scalar(league_select(Watchlist, league_id).where(Watchlist.asset_id == asset_id))
    w = w or Watchlist(league_id=league_id, asset_id=asset_id)
    w.above, w.below, w.priority, w.cooldown_s, w.enabled = above, below, priority, cooldown_s, enabled
    session.add(w)
    session.commit()
    return w


def delete_watch(session: Session, league_id: int, watch_id: int) -> None:
    """Delete one watch and its alert history (FK cascade)."""
    w = session.scalar(league_select(Watchlist, league_id).where(Watchlist.id == watch_id))
    if w is not None:
        session.delete(w)
        session.commit()
