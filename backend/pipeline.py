"""Scrape run: fetch from every board, classify, deduplicate, store, count."""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout, as_completed
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

import scraper
from classifier import CATEGORIES, classify, dedupe_key
from config import settings
from database import ALL_PLATFORMS, DailyCount, Job, JobSource, ScrapeRun, local_day, transaction, utcnow

log = logging.getLogger("tracker.pipeline")
_run_lock = threading.Lock()  # one run at a time in this process

_PER_YEAR = {"yearly": 1, "monthly": 12, "weekly": 52, "daily": 260, "hourly": 2080}


class RefreshTooSoon(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__(f"The boards were just checked. Try again in {retry_after} seconds.")
        self.retry_after = retry_after


def ingest(session: Session, platform: str, raw_jobs: list[scraper.RawJob], seen_at: datetime) -> dict[str, int]:
    """Store one board's postings. Returns how many were new, duplicates or unmatched."""
    today = local_day(seen_at)
    repost_cutoff = seen_at - timedelta(days=settings.repost_after_days)
    unmatched = 0
    prepared: dict[str, tuple[scraper.RawJob, str]] = {}
    for raw in raw_jobs:
        if urlsplit(raw.url).scheme not in ("http", "https"):
            continue  # these become links in the UI
        category = classify(raw.title, raw.description, title_first=settings.classify_title_first,
                            min_mentions=settings.description_min_mentions)
        if category is None:
            unmatched += 1
            continue
        prepared.setdefault(dedupe_key(raw.company, raw.title, raw.location, raw.url), (raw, category))

    keys, existing = list(prepared), {}
    for start in range(0, len(keys), 500):
        rows = session.scalars(select(Job).where(Job.dedupe_key.in_(keys[start:start + 500]))
                               .options(selectinload(Job.sources)))
        existing.update((job.dedupe_key, job) for job in rows)

    new = 0
    for key, (raw, category) in prepared.items():
        job = existing.get(key)
        annual = raw.salary_max or raw.salary_min
        if annual is not None:
            annual *= _PER_YEAR.get(raw.salary_interval or "yearly", 1)
        if job is None:
            new += 1
            job = Job(
                dedupe_key=key, title=raw.title, company=raw.company, location=raw.location, category=category,
                is_remote=raw.is_remote, first_seen_at=seen_at, seen_day=today,
                # Boards date in UTC, which can already be tomorrow here.
                date_posted=min(raw.date_posted, today) if raw.date_posted else None,
            )
            session.add(job)
        elif job.last_seen_at < repost_cutoff:
            new += 1  # gone for weeks and back again: count it as a new posting
            job.first_seen_at, job.seen_day = seen_at, today
            job.date_posted = min(raw.date_posted, today) if raw.date_posted else None
            job.sources.clear()
            session.flush()  # delete the old listings before re-adding the same platform
        job.last_seen_at = seen_at
        job.is_remote = job.is_remote or raw.is_remote
        if job.salary_annual is None and annual is not None:
            job.salary_min, job.salary_max = raw.salary_min, raw.salary_max
            job.salary_interval, job.salary_currency = raw.salary_interval, raw.salary_currency
            job.salary_annual = annual
        if all(source.platform != platform for source in job.sources):
            job.sources.append(JobSource(platform=platform, url=raw.url, seen_day=today))
    session.flush()
    return {"found": len(raw_jobs), "new": new, "unmatched": unmatched}


def snapshot_day(session: Session, day: date) -> None:
    """Rewrite one day's stored counts. Zeros are stored, so a missing day means "no run"."""
    counts = {(platform, category): 0 for platform in (*scraper.PLATFORMS, ALL_PLATFORMS) for category in CATEGORIES}
    for category, count in session.execute(
            select(Job.category, func.count()).where(Job.seen_day == day).group_by(Job.category)):
        counts[ALL_PLATFORMS, category] = count
    for platform, category, count in session.execute(
            select(JobSource.platform, Job.category, func.count()).join(JobSource.job)
            .where(JobSource.seen_day == day).group_by(JobSource.platform, Job.category)):
        counts[platform, category] = count
    session.execute(delete(DailyCount).where(DailyCount.day == day))
    session.add_all(DailyCount(day=day, platform=p, category=c, count=n) for (p, c), n in counts.items())


def _set_platform(run_id: int, platform: str, **values) -> None:
    with transaction() as session:
        run = session.get_one(ScrapeRun, run_id)
        # Assign a new dict: SQLAlchemy does not notice changes inside a JSON column.
        run.platforms = {**run.platforms, platform: {**run.platforms.get(platform, {}), **values}}


def _store_result(run_id: int, platform: str, result: scraper.FetchResult) -> None:
    now = utcnow()
    with transaction() as session:
        counts = ingest(session, platform, result.jobs, now)
        if result.status in (scraper.SUCCESS, scraper.PARTIAL):
            snapshot_day(session, local_day(now))
        session.get_one(ScrapeRun, run_id).new_jobs += counts["new"]
    _set_platform(run_id, platform, status=result.status, message=result.message, **counts)
    log.info("%s: %s %s %s", platform, result.status, counts, result.message)


def _execute(run_id: int) -> None:
    executor = ThreadPoolExecutor(max_workers=len(scraper.PLATFORMS), thread_name_prefix="board")
    try:
        futures = {executor.submit(adapter.fetch): adapter.platform for adapter in scraper.get_adapters()}
        pending = set(futures.values())
        try:
            for future in as_completed(futures, timeout=settings.platform_timeout_seconds):
                platform = futures[future]
                pending.discard(platform)
                try:
                    _store_result(run_id, platform, future.result())
                except Exception as exc:
                    log.exception("%s failed", platform)
                    _set_platform(run_id, platform, status=scraper.ERROR, message=f"{type(exc).__name__}"[:200])
        except FuturesTimeout:
            for platform in pending:
                _set_platform(run_id, platform, status=scraper.ERROR, message="Timed out")
    except Exception:
        log.exception("Run %s failed", run_id)
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
        try:
            _finish(run_id)
        finally:
            _run_lock.release()


def _finish(run_id: int) -> None:
    with transaction() as session:
        run = session.get_one(ScrapeRun, run_id)
        statuses = [entry.get("status") for entry in run.platforms.values()]
        if all(status == scraper.SUCCESS for status in statuses):
            run.status = "success"
        elif any(status in (scraper.SUCCESS, scraper.PARTIAL) for status in statuses):
            run.status = "partial"
        else:
            run.status = "failed"
        run.finished_at = utcnow()


def start_run(trigger: str) -> bool:
    """Start a run in the background. Returns False if one is already going."""
    if not _run_lock.acquire(blocking=False):
        return False
    try:
        with transaction() as session:
            last = session.scalar(select(ScrapeRun).order_by(ScrapeRun.id.desc()).limit(1))
            if trigger == "manual" and last and not settings.demo_mode:
                wait = settings.refresh_cooldown_seconds - (utcnow() - last.started_at).total_seconds()
                if wait > 0:
                    raise RefreshTooSoon(int(wait) + 1)
            run = ScrapeRun(trigger=trigger, status="running", started_at=utcnow(), new_jobs=0,
                            platforms={platform: {"status": "running"} for platform in scraper.PLATFORMS})
            session.add(run)
            session.flush()
            run_id = run.id
        threading.Thread(target=_execute, args=(run_id,), name="scrape-run", daemon=True).start()
    except BaseException:
        _run_lock.release()
        raise
    return True


def wait_until_idle() -> None:
    with _run_lock:
        pass


def close_interrupted_runs() -> None:
    """A run still marked as running at startup died with the previous process."""
    with transaction() as session:
        for run in session.scalars(select(ScrapeRun).where(ScrapeRun.status == "running")):
            run.status, run.finished_at = "failed", utcnow()
            run.platforms = {
                name: {**entry, "status": scraper.ERROR, "message": "Interrupted by a restart"}
                if entry.get("status") == "running" else entry
                for name, entry in run.platforms.items()}


def is_overdue() -> bool:
    """True if no run has started in the last 24 hours (new install, or the machine was off)."""
    with transaction() as session:
        last = session.scalar(select(func.max(ScrapeRun.started_at)))
    return last is None or utcnow() - last > timedelta(hours=24)
