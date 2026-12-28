"""Made-up postings for DEMO_MODE. They go through the real classifier, dedupe and counts.

Company names are invented. Links open a search on the named board, not a posting.
"""
from __future__ import annotations

import random
import time
from datetime import datetime, time as clock, timedelta, timezone
from urllib.parse import quote_plus

from sqlalchemy import select

from config import settings
from database import DailyCount, ScrapeRun, local_day, transaction, utcnow
from scraper import BLOCKED, PARTIAL, PLATFORMS, RATE_LIMITED, SUCCESS, Adapter, FetchResult, RawJob

_TITLES = {
    "AI/ML": (["AI Engineer", "Machine Learning Engineer", "LLM Application Engineer", "GenAI Developer",
               "NLP Scientist", "Computer Vision Engineer"], (135, 230)),
    "Data Engineer": (["Data Engineer", "ETL Developer", "Snowflake Developer", "Databricks Engineer",
                       "Big Data Engineer (Spark)", "BigQuery Analytics Engineer"], (115, 190)),
    "Java": (["Java Developer", "Java Full Stack Developer", "Spring Boot Engineer", "J2EE Developer",
              "Java Microservices Engineer"], (105, 175)),
    "Python": (["Python Developer", "Django Developer", "Backend Engineer (Python)", "FastAPI Developer",
                "Python Automation Engineer"], (105, 175)),
}
_WEIGHTS = {"AI/ML": 34, "Data Engineer": 44, "Java": 40, "Python": 29}
_LEVELS = ["", "", "", "Senior ", "Senior ", "Lead ", "Junior ", "Staff "]
_COMPANIES = [f"{a} {b}" for a in ("Alderpoint", "Brightmoor", "Cinderway", "Dovetree", "Eastlock", "Fernhollow",
                                   "Graniteline", "Harborvane", "Inkwell", "Juniper Row", "Kestrelford", "Larkmere")
              for b in ("Systems", "Health", "Financial", "Logistics", "Labs")]
_LOCATIONS = ["New York, NY", "Austin, TX", "Dallas, TX", "Seattle, WA", "San Francisco, CA", "Chicago, IL",
              "Atlanta, GA", "Charlotte, NC", "Boston, MA", "Denver, CO", "Jersey City, NJ", "Phoenix, AZ"]
_SHARE = {"LinkedIn": 0.55, "Indeed": 0.42, "Dice": 0.24, "Monster": 0.13}
_SEARCH_URL = {
    "LinkedIn": "https://www.linkedin.com/jobs/search/?keywords=",
    "Indeed": "https://www.indeed.com/jobs?q=",
    "Dice": "https://www.dice.com/jobs?q=",
    "Monster": "https://www.monster.com/jobs/search?q=",
}


def _postings(rng: random.Random, amount: int, day) -> dict[str, list[RawJob]]:
    boards: dict[str, list[RawJob]] = {platform: [] for platform in PLATFORMS}
    weights = [weight * rng.uniform(0.92, 1.1) for weight in _WEIGHTS.values()]
    for category in rng.choices(list(_TITLES), weights, k=amount):
        titles, (low, high) = _TITLES[category]
        title = rng.choice(_LEVELS) + rng.choice(titles)
        remote = rng.random() < 0.36
        pay = rng.randrange(low, high, 5) * 1000 if rng.random() < 0.6 else None
        hourly = pay is not None and rng.random() < 0.2
        company = rng.choice(_COMPANIES)
        location = "Remote" if remote and rng.random() < 0.5 else rng.choice(_LOCATIONS)
        platforms = [p for p in PLATFORMS if rng.random() < _SHARE[p]] or ["LinkedIn"]
        for platform in platforms:
            boards[platform].append(RawJob(
                title=title, company=company if platform != "Dice" else f"{company}, Inc.", location=location,
                url=_SEARCH_URL[platform] + quote_plus(title), description=f"Demo posting for a {title}.",
                is_remote=remote,
                salary_min=(round(pay / 2080) if hourly else pay) if pay else None,
                salary_max=(round(pay * 1.2 / 2080) if hourly else pay * 1.2) if pay else None,
                salary_interval=("hourly" if hourly else "yearly") if pay else None,
                salary_currency="USD" if pay else None,
                date_posted=day - timedelta(days=rng.choice([0, 0, 0, 1])),
            ))
    return boards


def seed_history(days: int = 30) -> None:
    """Fill in any of the last `days` days that have no counts yet."""
    from pipeline import ingest, snapshot_day

    now = utcnow()
    today = local_day(now)
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        with transaction() as session:
            if session.scalar(select(DailyCount.day).where(DailyCount.day == day).limit(1)):
                continue
            rng = random.Random(day.toordinal())
            volume = (150 if day.weekday() < 5 else 70) * rng.uniform(0.88, 1.12) * (1 + 0.006 * (days - offset))
            seen_at = min(
                datetime.combine(day, clock(12), settings.timezone).astimezone(timezone.utc).replace(tzinfo=None), now)
            if local_day(seen_at) != day:
                seen_at = now
            for platform, jobs in _postings(rng, int(volume), day).items():
                ingest(session, platform, jobs, seen_at)
            snapshot_day(session, day)
    with transaction() as session:
        if not session.scalar(select(ScrapeRun.id).limit(1)):
            session.add(ScrapeRun(
                trigger="demo", status="success", started_at=now, finished_at=now, new_jobs=0,
                platforms={p: {"status": SUCCESS, "message": "Demo data loaded"} for p in PLATFORMS}))


class DemoAdapter(Adapter):
    """Pretends to scrape: waits a little, then returns a few postings and a status."""

    def __init__(self, platform: str, jobs: list[RawJob], status: str) -> None:
        self.platform, self.jobs, self.status = platform, jobs, status

    def search(self, term, offset, limit):  # not used: fetch() is overridden
        raise NotImplementedError

    def fetch(self) -> FetchResult:
        time.sleep(random.uniform(1, 5))
        if self.status in (BLOCKED, RATE_LIMITED):
            return FetchResult(self.status, [], "Simulated: the board refused the request")
        if self.status == PARTIAL:
            return FetchResult(PARTIAL, self.jobs[: len(self.jobs) // 2 + 1], "Simulated: stopped early")
        return FetchResult(SUCCESS, self.jobs, "Simulated")


def demo_adapters() -> list[Adapter]:
    rng = random.Random()
    boards = _postings(rng, rng.randint(12, 24), local_day(utcnow()))
    statuses = {
        "LinkedIn": rng.choice([SUCCESS, SUCCESS, RATE_LIMITED]), "Indeed": SUCCESS,
        "Dice": rng.choice([SUCCESS, SUCCESS, PARTIAL]), "Monster": rng.choice([SUCCESS, BLOCKED]),
    }
    return [DemoAdapter(platform, boards[platform], statuses[platform]) for platform in PLATFORMS]
