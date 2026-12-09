"""Phase 7 on temp DBs: manual portfolio, Divine/Exalted valuation, league isolation (paper tables kept in schema)."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from test_collectors import _isolated_dirs, league, session  # noqa: F401
from test_phase6 import CX, seed_cx, seed_ninja

from poe2_lightning import portfolio
from poe2_lightning.ingest import STALE, asset_ids
from poe2_lightning.leagues import league_select
from poe2_lightning.models import (League, PaperTradingSession, Portfolio, PortfolioBalance, SimulatedTransaction,
                                   Transaction)

NOW = datetime(2026, 12, 3, 11, 30, tzinfo=UTC)


def two_leagues(s):
    return league(s).id, s.scalar(select(League.id).where(League.name != "Runes of Aldur"))


# --- portfolio + Divine conversion ---

def test_manual_entries_move_balance_and_value_in_divine_and_exalted(session):
    a = league(session).id
    seed_ninja(session, a, "divine", 1.0)
    seed_ninja(session, a, "exalted", 0.0025)  # 400 exalted per divine
    seed_ninja(session, a, "chaos", 0.05)
    ids = asset_ids(session, {"ninja:exalted": ("exalted", "Currency", None), "ninja:chaos": ("chaos", "Currency", None),
                              "ninja:divine": ("divine", "Currency", None)})
    p = portfolio.create_portfolio(session, a, "main", NOW)
    portfolio.record(session, a, p.id, ids["ninja:divine"], 2)
    portfolio.record(session, a, p.id, ids["ninja:exalted"], 400)
    portfolio.record(session, a, p.id, ids["ninja:chaos"], 30)
    portfolio.record(session, a, p.id, ids["ninja:chaos"], -10, note="spent")
    with pytest.raises(ValueError):
        portfolio.record(session, a, p.id, ids["ninja:chaos"], -21)  # can't go below zero
    v = portfolio.balances(session, a, p.id, NOW)
    by = {r["name"]: r for r in v["rows"]}
    assert by["chaos"]["quantity"] == 20 and by["chaos"]["value_divine"] == pytest.approx(1.0)
    assert v["total_divine"] == pytest.approx(2 + 1 + 1) and v["total_exalted"] == pytest.approx(1600)
    assert v["flags"] == [] and len(session.scalars(league_select(Transaction, a)).all()) == 4


def test_cx_pair_prices_an_asset_ninja_lacks_and_stale_is_flagged(session):
    a = league(session).id
    seed_cx(session, a, 400, 420, ts=NOW - timedelta(days=3))  # 1 divine -> 410 exalted, three days old
    ids = asset_ids(session, {CX + "CurrencyAddModToRare": ("CurrencyAddModToRare", "cx", None),
                              "ninja:unpriced": ("unpriced", "Currency", None)})
    p = portfolio.create_portfolio(session, a, "cx", NOW)
    portfolio.record(session, a, p.id, ids[CX + "CurrencyAddModToRare"], 820)
    portfolio.record(session, a, p.id, ids["ninja:unpriced"], 5)
    v = portfolio.balances(session, a, p.id, NOW)
    by = {r["name"]: r for r in v["rows"]}
    assert by["CurrencyAddModToRare"]["value_divine"] == pytest.approx(2.0)
    assert by["CurrencyAddModToRare"]["status"] == STALE and by["unpriced"]["value_divine"] is None
    assert v["total_divine"] == pytest.approx(2.0) and {"STALE", "UNPRICED", "NO_EXALTED_RATE"} <= set(v["flags"])


def test_non_divine_reference_converts_through_divine_line(session):
    rates = portfolio.value_holdings({1: 10}, {1: dict(divine=0.1, status="FRESH", estimated=True, source="x")},
                                     {1: "x"}, None)
    assert rates["total_divine"] == 1.0 and rates["total_exalted"] is None
    assert set(rates["flags"]) == {"ESTIMATED", "NO_EXALTED_RATE"}


# --- league isolation ---

def test_new_tables_are_league_isolated(session):
    a, b = two_leagues(session)
    aid = asset_ids(session, {"ninja:chaos": ("chaos", "Currency", None)})["ninja:chaos"]
    pa = portfolio.create_portfolio(session, a, "same name", NOW)
    portfolio.create_portfolio(session, b, "same name", NOW)  # names are per league
    portfolio.record(session, a, pa.id, aid, 5)
    assert session.scalars(league_select(PortfolioBalance, b)).all() == []
    assert len(session.scalars(league_select(Portfolio, b)).all()) == 1
    with pytest.raises(ValueError):
        portfolio.record(session, b, pa.id, aid, 1)  # a's portfolio, read through b
    # the DB itself refuses a child that points at another league's parent
    for row in (Transaction(league_id=b, portfolio_id=pa.id, ts=NOW, asset_id=aid, quantity=1),
                PortfolioBalance(league_id=b, portfolio_id=pa.id, asset_id=aid, quantity=1)):
        session.add(row)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    ps = PaperTradingSession(league_id=a, name="s", created_at=NOW, starting_divine=1)
    session.add(ps)
    session.commit()
    session.add(SimulatedTransaction(league_id=b, session_id=ps.id, ts=NOW, asset_id=aid, quantity=1,
                                     price_divine=1, cost_divine=0))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_paper_rows_must_be_simulated(session):
    a = league(session).id
    session.add(PaperTradingSession(league_id=a, name="x", created_at=NOW, starting_divine=1, quality_status="ESTIMATED"))
    with pytest.raises(IntegrityError):
        session.commit()
