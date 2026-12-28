"""Tables, engine and session handling. Works on SQLite and PostgreSQL."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, event,
)
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from config import DATA_DIR, settings

ALL_PLATFORMS = "all"  # DailyCount.platform value for the deduplicated total


def utcnow() -> datetime:
    """Naive UTC. SQLite drops time zones, so every stored datetime uses this form."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def local_day(moment: datetime) -> date:
    return moment.replace(tzinfo=timezone.utc).astimezone(settings.timezone).date()


class Base(DeclarativeBase):
    pass


class Job(Base):
    """One unique posting, however many boards carry it."""
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20), index=True)
    is_remote: Mapped[bool] = mapped_column(default=False, index=True)
    salary_min: Mapped[float | None] = mapped_column(Float)
    salary_max: Mapped[float | None] = mapped_column(Float)
    salary_interval: Mapped[str | None] = mapped_column(String(20))
    salary_currency: Mapped[str | None] = mapped_column(String(8))
    salary_annual: Mapped[float | None] = mapped_column(Float)  # for sorting only
    date_posted: Mapped[date | None] = mapped_column(Date)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)
    seen_day: Mapped[date] = mapped_column(Date, index=True)  # first_seen_at in TIMEZONE

    sources: Mapped[list["JobSource"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="JobSource.id")


class JobSource(Base):
    """One board's listing of a job."""
    __tablename__ = "job_sources"
    __table_args__ = (UniqueConstraint("job_id", "platform"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(20), index=True)
    url: Mapped[str] = mapped_column(Text)
    seen_day: Mapped[date] = mapped_column(Date, index=True)

    job: Mapped[Job] = relationship(back_populates="sources")


class DailyCount(Base):
    """Stored history: new postings per day, platform and category."""
    __tablename__ = "daily_counts"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    platform: Mapped[str] = mapped_column(String(20), primary_key=True)
    category: Mapped[str] = mapped_column(String(20), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


class ScrapeRun(Base):
    __tablename__ = "scrape_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    trigger: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # running | success | partial | failed
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    new_jobs: Mapped[int] = mapped_column(Integer, default=0)
    platforms: Mapped[dict] = mapped_column(JSON, default=dict)


if make_url(settings.database_url).get_backend_name() == "sqlite":
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    engine = create_engine(settings.database_url, connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(connection, _record) -> None:
        connection.execute("PRAGMA journal_mode=WAL")  # reads keep working during a scrape
        connection.execute("PRAGMA foreign_keys=ON")
else:
    engine = create_engine(settings.database_url, pool_pre_ping=True)

SessionLocal = sessionmaker(engine, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    with SessionLocal() as session:
        yield session


@contextmanager
def transaction() -> Iterator[Session]:
    with SessionLocal.begin() as session:
        yield session
