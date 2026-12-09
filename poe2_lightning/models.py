"""Core tables (docs/ARCHITECTURE.md §4). All timestamps are UTC."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, CheckConstraint, Enum, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class QualityStatus(StrEnum):
    # STALE / UNAVAILABLE are computed at read time, never stored.
    RECENT_OBSERVATION = "RECENT_OBSERVATION"
    HISTORICAL = "HISTORICAL"
    AGGREGATED = "AGGREGATED"
    ESTIMATED = "ESTIMATED"
    SIMULATED = "SIMULATED"


class LeagueStatus(StrEnum):
    ACTIVE = "active"
    ENDED = "ended"


def _enum(cls):
    return Enum(cls, native_enum=False, create_constraint=True, values_callable=lambda e: [m.value for m in e], length=32)


class League(Base):
    __tablename__ = "leagues"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)  # exact API name
    realm: Mapped[str] = mapped_column(String(16), default="poe2")
    is_hardcore: Mapped[bool] = mapped_column(default=False)
    is_permanent: Mapped[bool] = mapped_column(default=False)
    is_private: Mapped[bool] = mapped_column(default=False)
    status: Mapped[LeagueStatus] = mapped_column(_enum(LeagueStatus), default=LeagueStatus.ACTIVE)
    first_seen: Mapped[datetime]
    last_seen: Mapped[datetime]


class DataSource(Base):
    __tablename__ = "data_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(32))
    base_url: Mapped[str] = mapped_column(String(255))
    freshness_threshold_s: Mapped[int]


class SourceStatus(Base):
    __tablename__ = "source_status"
    __table_args__ = (UniqueConstraint("source_id", "league_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"))
    league_id: Mapped[int | None] = mapped_column(ForeignKey("leagues.id"))  # NULL = source-wide
    last_attempt: Mapped[datetime | None]
    last_success: Mapped[datetime | None]
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None]
    rate_limited_until: Mapped[datetime | None]


class Asset(Base):
    """League-independent identity of a tradeable thing."""

    __tablename__ = "assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64), index=True)
    details_id: Mapped[str | None] = mapped_column(String(200))
    cx_name: Mapped[str | None] = mapped_column(String(200))  # poe.ninja line: its image file name = CX path basename
    icon_url: Mapped[str | None] = mapped_column(String(500))  # poe.ninja item art on the official CDN


class PriceHistory(Base):
    __tablename__ = "price_history"
    __table_args__ = (
        UniqueConstraint("league_id", "asset_id", "ts", "source_id"),
        Index("ix_price_history_league_asset_ts", "league_id", "asset_id", "ts"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    ts: Mapped[datetime] = mapped_column(index=True)
    value: Mapped[float]
    reference_currency: Mapped[str] = mapped_column(String(32))
    volume: Mapped[float | None]
    listing_count: Mapped[int | None]
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"))
    quality_status: Mapped[QualityStatus] = mapped_column(_enum(QualityStatus))


class CurrencyRate(Base):
    __tablename__ = "currency_rates"
    __table_args__ = (
        UniqueConstraint("league_id", "ts", "base_asset_id", "quote_asset_id", "source_id"),
        Index("ix_currency_rates_league_ts", "league_id", "ts"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    ts: Mapped[datetime]
    base_asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    quote_asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    ratio_low: Mapped[float | None]
    ratio_high: Mapped[float | None]
    volume: Mapped[float | None]
    stock_low: Mapped[float | None]
    stock_high: Mapped[float | None]
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"))
    quality_status: Mapped[QualityStatus] = mapped_column(_enum(QualityStatus))


class MarketSnapshot(Base):
    """One row per collection run; raw_hash blocks re-ingesting the same payload."""

    __tablename__ = "market_snapshots"
    __table_args__ = (UniqueConstraint("league_id", "source_id", "raw_hash"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    ts: Mapped[datetime] = mapped_column(index=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"))
    record_count: Mapped[int]
    raw_hash: Mapped[str] = mapped_column(String(64))
    extra: Mapped[dict | None] = mapped_column(JSON)


# --- Phase 7: portfolio (manual entries) and paper trading (always SIMULATED). Values in Divine (D-007). ---
# Children carry (parent_id, league_id) as a composite FK, so a row can never point at another league's parent.


class Portfolio(Base):
    __tablename__ = "portfolio"
    __table_args__ = (UniqueConstraint("league_id", "name"), UniqueConstraint("id", "league_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime]


class PortfolioBalance(Base):
    """Current quantity of one asset held in a portfolio; kept in step with `transactions`."""

    __tablename__ = "portfolio_balances"
    __table_args__ = (UniqueConstraint("portfolio_id", "asset_id"),
                      ForeignKeyConstraint(["portfolio_id", "league_id"], ["portfolio.id", "portfolio.league_id"]))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    portfolio_id: Mapped[int]
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    quantity: Mapped[float]


class Transaction(Base):
    """A manual entry by the user (the tool never trades, D-001). quantity > 0 adds, < 0 removes."""

    __tablename__ = "transactions"
    __table_args__ = (ForeignKeyConstraint(["portfolio_id", "league_id"], ["portfolio.id", "portfolio.league_id"]),)
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    portfolio_id: Mapped[int] = mapped_column(index=True)
    ts: Mapped[datetime]
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    quantity: Mapped[float]
    price_divine: Mapped[float | None]  # per unit, as the user entered it
    note: Mapped[str | None] = mapped_column(String(200))


class PaperTradingSession(Base):
    __tablename__ = "paper_trading_sessions"
    __table_args__ = (UniqueConstraint("id", "league_id"), CheckConstraint("quality_status = 'SIMULATED'"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime]
    starting_divine: Mapped[float]
    params: Mapped[dict | None] = mapped_column(JSON)  # strategy, costs, asset, as run
    quality_status: Mapped[QualityStatus] = mapped_column(_enum(QualityStatus), default=QualityStatus.SIMULATED)


class SimulatedTransaction(Base):
    __tablename__ = "simulated_transactions"
    __table_args__ = (
        ForeignKeyConstraint(["session_id", "league_id"],
                             ["paper_trading_sessions.id", "paper_trading_sessions.league_id"]),
        CheckConstraint("quality_status = 'SIMULATED'"),
        Index("ix_simulated_transactions_session_ts", "session_id", "ts"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    session_id: Mapped[int]
    ts: Mapped[datetime]
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    quantity: Mapped[float]  # > 0 buy, < 0 sell
    price_divine: Mapped[float]  # fill price per unit, costs included
    cost_divine: Mapped[float]  # ESTIMATED spread + slippage paid on this fill
    quality_status: Mapped[QualityStatus] = mapped_column(_enum(QualityStatus), default=QualityStatus.SIMULATED)


class Watchlist(Base):
    """One watched asset in one league, with its alert thresholds (Phase 9). A NULL threshold is off."""
    __tablename__ = "watchlist"
    __table_args__ = (UniqueConstraint("id", "league_id"), UniqueConstraint("league_id", "asset_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    above: Mapped[float | None]  # alert when the latest price >= above (in its reference currency)
    below: Mapped[float | None]  # alert when the latest price <= below
    priority: Mapped[int] = mapped_column(default=2)  # 1 high, 2 normal, 3 low
    cooldown_s: Mapped[int] = mapped_column(default=3600)
    enabled: Mapped[bool] = mapped_column(default=True)


class SavedBuild(Base):
    """An imported build (builds.import_build dict incl. its ESTIMATED rare prices) kept in one league,
    with an optional budget: alerts.evaluate fires when its total drops to or below the budget."""
    __tablename__ = "saved_builds"
    __table_args__ = (UniqueConstraint("league_id", "name"), UniqueConstraint("id", "league_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict] = mapped_column(JSON)
    budget: Mapped[float | None]  # divine; NULL = no alert
    created_at: Mapped[datetime]


class OpportunityScore(Base):
    """Hourly snapshot of market.scan for one asset in one league (score history; pruned by retention)."""
    __tablename__ = "opportunity_scores"
    __table_args__ = (Index("ix_opportunity_scores_league_asset_ts", "league_id", "asset_id", "ts"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    ts: Mapped[datetime] = mapped_column(index=True)
    score: Mapped[float]
    confidence: Mapped[float]


class AlertStatus(StrEnum):
    PENDING = "pending"      # not sent yet, or a failed send waiting for retry
    DELIVERED = "delivered"  # webhook answered 2xx; nothing else sets this
    FAILED = "failed"        # every retry failed
    LOCAL = "local"          # no webhook configured: shown on the dashboard only


class Alert(Base):
    """Alert history. Dedupe: no new alert with the same key inside the watch's cooldown."""
    __tablename__ = "alerts"
    __table_args__ = (
        ForeignKeyConstraint(["watch_id", "league_id"], ["watchlist.id", "watchlist.league_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["build_id", "league_id"], ["saved_builds.id", "saved_builds.league_id"],
                             ondelete="CASCADE"),
        Index("ix_alerts_league_key_created", "league_id", "dedupe_key", "created_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    league_id: Mapped[int] = mapped_column(ForeignKey("leagues.id"), index=True)
    watch_id: Mapped[int | None]  # a watchlist alert ...
    build_id: Mapped[int | None]  # ... or a saved-build budget alert
    dedupe_key: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime]
    priority: Mapped[int]
    message: Mapped[str] = mapped_column(String(500))
    status: Mapped[AlertStatus] = mapped_column(_enum(AlertStatus), default=AlertStatus.PENDING)
    attempts: Mapped[int] = mapped_column(default=0)
    last_attempt: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(200))  # never contains the webhook URL


class Heartbeat(Base):
    """Worker liveness (not league data). One row per component."""
    __tablename__ = "heartbeat"
    component: Mapped[str] = mapped_column(String(32), primary_key=True)
    pid: Mapped[int]
    started_at: Mapped[datetime]
    beat_at: Mapped[datetime]
    stopped_at: Mapped[datetime | None]  # set on graceful shutdown; NULL + old beat_at = crashed
