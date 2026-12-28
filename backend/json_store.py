"""Keep the results as JSON files in the repository, for the free GitHub + Vercel setup.

    data/meta.json              latest run, time of the last good run, time zone
    data/daily_counts.json      {day: {platform: {category: count}}}
    data/jobs/YYYY-MM-DD.json   unique jobs first seen on that day

Each run loads the files into an empty SQLite database, scrapes, and writes them back.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

import analytics
from config import settings
from database import DailyCount, Job, JobSource, ScrapeRun

_JOB_FIELDS = ("id", "title", "company", "location", "category", "is_remote", "salary_min", "salary_max",
               "salary_interval", "salary_currency", "salary_annual", "dedupe_key")


def _read(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _moment(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.removesuffix("Z")) if value else None


def load(session: Session, folder: Path) -> None:
    for path in sorted((folder / "jobs").glob("*.json")):
        for item in _read(path, []):
            session.add(Job(
                **{name: item[name] for name in _JOB_FIELDS},
                date_posted=date.fromisoformat(item["date_posted"]) if item["date_posted"] else None,
                first_seen_at=_moment(item["first_seen_at"]), last_seen_at=_moment(item["last_seen_at"]),
                seen_day=date.fromisoformat(path.stem),
                sources=[JobSource(platform=source["platform"], url=source["url"],
                                   seen_day=date.fromisoformat(source["seen_day"])) for source in item["sources"]],
            ))
    for day, platforms in _read(folder / "daily_counts.json", {}).items():
        for platform, categories in platforms.items():
            for category, count in categories.items():
                session.add(DailyCount(day=date.fromisoformat(day), platform=platform, category=category, count=count))
    run = _read(folder / "meta.json", {}).get("run")
    if run:
        session.add(ScrapeRun(
            id=run["id"], trigger=run["trigger"], status=run["status"], new_jobs=run["new_jobs"],
            started_at=_moment(run["started_at"]), finished_at=_moment(run["finished_at"]),
            platforms={board["platform"]: {k: v for k, v in board.items() if k != "platform"}
                       for board in run["platforms"]}))


def save(session: Session, folder: Path) -> None:
    days: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for job in session.scalars(select(Job).options(selectinload(Job.sources)).order_by(Job.id)):
        days[job.seen_day.isoformat()].append({
            **{name: getattr(job, name) for name in _JOB_FIELDS},
            "date_posted": job.date_posted and job.date_posted.isoformat(),
            "first_seen_at": analytics.iso(job.first_seen_at), "last_seen_at": analytics.iso(job.last_seen_at),
            "sources": [{"platform": source.platform, "url": source.url, "seen_day": source.seen_day.isoformat()}
                        for source in job.sources],
        })
    for day, jobs in days.items():
        _write(folder / "jobs" / f"{day}.json", jobs)
    for path in (folder / "jobs").glob("*.json"):
        if path.stem not in days:  # its jobs were all reposted, so they moved to a later day
            path.unlink()

    counts: dict[str, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(dict))
    for row in session.scalars(select(DailyCount).order_by(DailyCount.day, DailyCount.platform, DailyCount.category)):
        counts[row.day.isoformat()][row.platform][row.category] = row.count
    _write(folder / "daily_counts.json", counts)

    updated = session.scalar(select(func.max(ScrapeRun.finished_at))
                             .where(ScrapeRun.status.in_(("success", "partial"))))
    previous = _read(folder / "meta.json", {}).get("last_updated")
    _write(folder / "meta.json", {
        "timezone": settings.timezone.key,
        "last_updated": analytics.iso(updated) or previous,  # a failed run keeps the old time
        "run": analytics.latest_run(session),
    })
