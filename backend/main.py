"""FastAPI app: JSON endpoints and the daily scheduler."""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Any, Literal

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

import analytics
import pipeline
from config import settings
from database import get_session, init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


def _daily_job() -> None:
    if settings.demo_mode:
        from demo_data import seed_history
        seed_history()
    pipeline.start_run("scheduled")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    pipeline.close_interrupted_runs()
    scheduler = BackgroundScheduler(timezone=settings.timezone)
    if settings.demo_mode:
        from demo_data import seed_history
        seed_history()
    if settings.scheduler_enabled:
        # A laptop that was asleep at the set time still runs the job within 6 hours.
        scheduler.add_job(_daily_job, "cron", hour=settings.scrape_hour, minute=settings.scrape_minute,
                          id="daily-scrape", coalesce=True, max_instances=1, misfire_grace_time=6 * 3600)
        scheduler.start()
        if not settings.demo_mode and pipeline.is_overdue():
            pipeline.start_run("catch-up")
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Daily Jobs Tracker API", lifespan=lifespan)
Db = Annotated[Session, Depends(get_session)]


@app.get("/api/health")
def health(db: Db) -> dict[str, Any]:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "demo_mode": settings.demo_mode}


@app.get("/api/summary")
def get_summary(db: Db) -> dict[str, Any]:
    return analytics.summary(db)


@app.get("/api/breakdown")
def get_breakdown(db: Db, day: date | None = None) -> dict[str, Any]:
    return analytics.breakdown(db, day)


@app.get("/api/trend")
def get_trend(db: Db, days: Annotated[int, Query(ge=2, le=90)] = 30) -> list[dict[str, Any]]:
    return analytics.trend(db, days)


@app.get("/api/jobs")
def get_jobs(
    db: Db,
    q: Annotated[str, Query(max_length=100)] = "",
    category: Literal["AI/ML", "Data Engineer", "Java", "Python"] | None = None,
    platform: Literal["LinkedIn", "Indeed", "Dice", "Monster"] | None = None,
    remote: bool | None = None,
    location: Annotated[str, Query(max_length=100)] = "",
    sort: Literal["newest", "salary", "company"] = "newest",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict[str, Any]:
    return analytics.list_jobs(db, q=q, category=category, platform=platform, remote=remote,
                               location=location, sort=sort, page=page, page_size=page_size)


@app.get("/api/refresh")
def refresh_status(db: Db) -> dict[str, Any] | None:
    return analytics.latest_run(db)


@app.post("/api/refresh", status_code=202)
def refresh(db: Db) -> dict[str, Any] | None:
    """Start a run, or report the one already going."""
    try:
        pipeline.start_run("manual")
    except pipeline.RefreshTooSoon as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.retry_after)}) from exc
    return analytics.latest_run(db)
