"""Read-only queries behind the dashboard."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from classifier import CATEGORIES
from config import settings
from database import ALL_PLATFORMS, DailyCount, Job, JobSource, ScrapeRun, local_day, utcnow
from scraper import PLATFORMS


def iso(moment: datetime | None) -> str | None:
    return f"{moment.isoformat(timespec='seconds')}Z" if moment else None


def _unique_counts(session: Session, since: date | None = None) -> dict[date, dict[str, int]]:
    query = select(DailyCount).where(DailyCount.platform == ALL_PLATFORMS)
    if since:
        query = query.where(DailyCount.day >= since)
    days: dict[date, dict[str, int]] = defaultdict(dict)
    for row in session.scalars(query):
        days[row.day][row.category] = row.count
    return dict(sorted(days.items()))


def top_growing(session: Session) -> dict[str, Any] | None:
    """The category that gained most, in percent, between the two latest tracked days."""
    days = _unique_counts(session, local_day(utcnow()) - timedelta(days=60))
    if len(days) < 2:
        return None
    (previous_day, previous), (latest_day, latest) = list(days.items())[-2:]

    def growth(category: str) -> float:
        before, now = previous.get(category, 0), latest.get(category, 0)
        return (now - before) / before if before else float(now)

    best = max(CATEGORIES, key=growth)
    before, now = previous.get(best, 0), latest.get(best, 0)
    return {
        "category": best if now > before else None,  # None: nothing grew
        "current": now, "previous": before,
        "change_pct": round(100 * (now - before) / before, 1) if before else None,
        "current_day": latest_day.isoformat(), "previous_day": previous_day.isoformat(),
    }


def summary(session: Session) -> dict[str, Any]:
    since = utcnow() - timedelta(hours=24)
    total, remote = 0, 0
    for is_remote, count in session.execute(
            select(Job.is_remote, func.count()).where(Job.first_seen_at >= since).group_by(Job.is_remote)):
        total += count
        remote += count if is_remote else 0
    updated = session.scalar(select(func.max(ScrapeRun.finished_at))
                             .where(ScrapeRun.status.in_(("success", "partial"))))
    return {
        "demo_mode": settings.demo_mode,
        "timezone": settings.timezone.key,
        "total_24h": total, "remote_24h": remote,
        "remote_pct": round(100 * remote / total) if total else None,
        "top_growing": top_growing(session),
        "last_updated": iso(updated),
    }


def breakdown(session: Session, day: date | None) -> dict[str, Any]:
    """One day's listings per category and platform, plus the deduplicated count."""
    days = list(session.scalars(select(DailyCount.day).distinct().order_by(DailyCount.day.desc()).limit(30)))
    day = day or (days[0] if days else None)
    rows = {category: {"category": category, "unique": 0, **dict.fromkeys(PLATFORMS, 0)} for category in CATEGORIES}
    for row in session.scalars(select(DailyCount).where(DailyCount.day == day)):
        if row.category in rows:
            rows[row.category]["unique" if row.platform == ALL_PLATFORMS else row.platform] = row.count
    return {"day": day and day.isoformat(), "days": [d.isoformat() for d in days], "rows": list(rows.values())}


def trend(session: Session, days: int) -> list[dict[str, Any]]:
    """Unique new jobs per day. Days without a run are null, not zero."""
    today = local_day(utcnow())
    start = today - timedelta(days=days - 1)
    counts = _unique_counts(session, start)
    result = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        values = counts.get(day)
        result.append({
            "day": day.isoformat(),
            **{category: values.get(category, 0) if values else None for category in CATEGORIES},
            "total": sum(values.values()) if values else None,
        })
    return result


def _contains(column, text: str):
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(f"%{escaped}%", escape="\\")


def list_jobs(session: Session, *, q: str, category: str | None, platform: str | None, remote: bool | None,
              location: str, sort: str, page: int, page_size: int) -> dict[str, Any]:
    query = select(Job)
    for word in q.split():
        query = query.where(or_(_contains(Job.title, word), _contains(Job.company, word)))
    if category:
        query = query.where(Job.category == category)
    if platform:
        query = query.where(Job.sources.any(JobSource.platform == platform))
    if remote is not None:
        query = query.where(Job.is_remote == remote)
    if location.strip():
        query = query.where(_contains(Job.location, location.strip()))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = {
        "newest": (Job.date_posted.desc().nulls_last(), Job.first_seen_at.desc()),
        "salary": (Job.salary_annual.desc().nulls_last(),),
        "company": (func.lower(Job.company).asc().nulls_last(),),
    }[sort]
    jobs = session.scalars(query.options(selectinload(Job.sources)).order_by(*order, Job.id.desc())
                           .limit(page_size).offset((page - 1) * page_size))
    return {"total": total, "page": page, "page_size": page_size, "items": [{
        "id": job.id, "title": job.title, "company": job.company, "location": job.location,
        "category": job.category, "is_remote": job.is_remote,
        "salary_min": job.salary_min, "salary_max": job.salary_max,
        "salary_interval": job.salary_interval, "salary_currency": job.salary_currency,
        "date_posted": job.date_posted and job.date_posted.isoformat(),
        "sources": [{"platform": source.platform, "url": source.url} for source in job.sources],
    } for job in jobs]}


def latest_run(session: Session) -> dict[str, Any] | None:
    run = session.scalar(select(ScrapeRun).order_by(ScrapeRun.id.desc()).limit(1))
    return run and {
        "id": run.id, "trigger": run.trigger, "status": run.status, "new_jobs": run.new_jobs,
        "started_at": iso(run.started_at), "finished_at": iso(run.finished_at),
        "platforms": [{"platform": name, **run.platforms.get(name, {"status": "running"})} for name in PLATFORMS],
    }
