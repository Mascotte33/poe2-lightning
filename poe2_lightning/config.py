from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from poe2_lightning import __version__

ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = f"poe2-lightning/{__version__} (+https://github.com/Mascotte33/poe2-lightning)"


class Settings(BaseSettings):
    """Read from environment / local .env. Env names: POE2L_<FIELD>, except DISCORD_WEBHOOK_URL."""

    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_prefix="POE2L_", extra="ignore")

    data_dir: Path = ROOT / "data"
    log_dir: Path = ROOT / "logs"
    backup_dir: Path = ROOT / "backups"
    log_level: str = "INFO"
    backup_keep: int = 7
    default_league: str = ""  # pin the dashboard's default league by name (else the newest public softcore league)
    private_leagues: str = ""  # comma-separated private league names to track from CX data (no poe.ninja for them)
    retention_days: int = 90  # price_history / currency_rates / market_snapshots older than this are pruned; 0 = keep all
    discord_webhook_url: SecretStr = Field(SecretStr(""), validation_alias="DISCORD_WEBHOOK_URL")  # never logged or shown

    @property
    def private_league_names(self) -> set[str]:
        return {n.strip() for n in self.private_leagues.split(",") if n.strip()}

    @property
    def db_url(self) -> str:
        return f"sqlite:///{(self.data_dir / 'poe2_lightning.db').as_posix()}"


settings = Settings()
