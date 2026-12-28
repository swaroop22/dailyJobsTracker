"""All runtime settings, read once from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).parent / "data"))


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def _database_url(demo_mode: bool) -> str:
    """Demo rows live in their own database, so they can never mix with real postings."""
    if demo_mode:
        return os.getenv("DEMO_DATABASE_URL") or f"sqlite:///{DATA_DIR / 'demo.db'}"
    url = os.getenv("DATABASE_URL") or f"sqlite:///{DATA_DIR / 'jobs.db'}"
    # Render and Heroku hand out postgres:// URLs; SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


@dataclass(frozen=True)
class Settings:
    demo_mode: bool = field(default_factory=lambda: _bool("DEMO_MODE", True))
    timezone: ZoneInfo = field(default_factory=lambda: ZoneInfo(os.getenv("TIMEZONE", "America/New_York")))

    # Scheduler
    scheduler_enabled: bool = field(default_factory=lambda: _bool("SCHEDULER_ENABLED", True))
    scrape_hour: int = field(default_factory=lambda: int(os.getenv("SCRAPE_HOUR", "6")))
    scrape_minute: int = field(default_factory=lambda: int(os.getenv("SCRAPE_MINUTE", "0")))
    refresh_cooldown_seconds: int = field(default_factory=lambda: int(os.getenv("REFRESH_COOLDOWN_SECONDS", "300")))

    # Search
    search_terms: list[str] = field(default_factory=lambda: _list(
        "SEARCH_TERMS", "AI Engineer,Data Engineer,Java Developer,Python Developer,Machine Learning Engineer"))
    search_location: str = field(default_factory=lambda: os.getenv("SEARCH_LOCATION", "United States"))
    country_indeed: str = field(default_factory=lambda: os.getenv("COUNTRY_INDEED", "usa"))
    results_per_term: int = field(default_factory=lambda: int(os.getenv("RESULTS_PER_TERM", "50")))
    hours_old: int = field(default_factory=lambda: int(os.getenv("HOURS_OLD", "24")))
    linkedin_fetch_description: bool = field(default_factory=lambda: _bool("LINKEDIN_FETCH_DESCRIPTION", False))
    request_delay_seconds: float = field(default_factory=lambda: float(os.getenv("REQUEST_DELAY_SECONDS", "3")))
    platform_timeout_seconds: int = field(default_factory=lambda: int(os.getenv("PLATFORM_TIMEOUT_SECONDS", "900")))

    # Network and optional feeds
    proxies: list[str] = field(default_factory=lambda: _list("PROXIES"))
    monster_feed_url: str = field(default_factory=lambda: os.getenv("MONSTER_FEED_URL", ""))
    monster_feed_key: str = field(default_factory=lambda: os.getenv("MONSTER_FEED_KEY", ""))

    # Classification and deduplication
    classify_title_first: bool = field(default_factory=lambda: _bool("CLASSIFY_TITLE_FIRST", True))
    description_min_mentions: int = field(default_factory=lambda: int(os.getenv("DESCRIPTION_MIN_MENTIONS", "1")))
    repost_after_days: int = field(default_factory=lambda: int(os.getenv("REPOST_AFTER_DAYS", "30")))

    @property
    def database_url(self) -> str:
        return _database_url(self.demo_mode)


settings = Settings()
