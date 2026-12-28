"""One adapter per job board.

Every adapter returns a FetchResult and never raises for a blocked board, so one site
failing cannot stop the others. To add a board, write a subclass of Adapter and list it
in live_adapters().
"""
from __future__ import annotations

import html
import json
import logging
import math
import random
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup

from config import settings

log = logging.getLogger("tracker.scraper")

PLATFORMS = ("LinkedIn", "Indeed", "Dice", "Monster")

SUCCESS, PARTIAL, BLOCKED, RATE_LIMITED, ERROR = "success", "partial", "blocked", "rate_limited", "error"


@dataclass
class RawJob:
    title: str
    company: str | None
    location: str | None
    url: str
    description: str = ""
    is_remote: bool = False
    salary_min: float | None = None
    salary_max: float | None = None
    salary_interval: str | None = None
    salary_currency: str | None = None
    date_posted: date | None = None

    def __post_init__(self) -> None:
        # Some boards send "R&amp;D". Decode it, or it shows as is and breaks deduplication.
        self.title = html.unescape(self.title)
        self.company = html.unescape(self.company) if self.company else self.company
        self.location = html.unescape(self.location) if self.location else self.location


@dataclass
class FetchResult:
    status: str
    jobs: list[RawJob] = field(default_factory=list)
    message: str = ""


class BoardError(Exception):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status


def error_status(text: str) -> str:
    """Map an error message to a status. 429 goes first: JobSpy words it as "blocked" too."""
    text = text.lower()
    if re.search(r"\b429\b|too many requests|rate.?limit", text):
        return RATE_LIMITED
    if re.search(r"\b40[13]\b|\b999\b|blocked|captcha|forbidden|access denied", text):
        return BLOCKED
    return ERROR


def _check(response: httpx.Response) -> None:
    if response.status_code >= 400:
        reason = f"HTTP {response.status_code}"
        raise BoardError(error_status(reason), reason)


def _local_date(value: Any) -> date | None:
    """Parse an ISO date or datetime into a calendar day in the configured time zone."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(settings.timezone).date() if parsed.tzinfo else parsed.date()


class Adapter(ABC):
    platform: str
    batch_size: int | None = None  # None: fetch each term in one go

    def fetch(self) -> FetchResult:
        """Run every search, keeping whatever was collected before a failure.

        Boards with a batch_size go round all the terms one batch at a time. If the board
        cuts us off, each category has then lost about as much as the others, instead of the
        last terms getting nothing.
        """
        jobs: dict[str, RawJob] = {}
        problem: BoardError | None = None
        limit = settings.results_per_term
        batch = min(self.batch_size or limit, limit)
        searches = [(term, offset) for offset in range(0, limit, batch) for term in settings.search_terms]
        exhausted: set[str] = set()
        for index, (term, offset) in enumerate(searches):
            if term in exhausted:
                continue
            if index:
                time.sleep(settings.request_delay_seconds)
            try:
                found, warning = self.search(term, offset, min(batch, limit - offset))
            except BoardError as exc:
                problem = exc
            except Exception as exc:  # network failure, or the site changed its markup
                log.warning("%s: search %r failed", self.platform, term, exc_info=True)
                problem = BoardError(error_status(str(exc)), f"{type(exc).__name__}: {exc}"[:200])
            else:
                jobs.update((job.url, job) for job in found)
                if not found:
                    exhausted.add(term)
                if warning:
                    problem = BoardError(error_status(warning), warning[:200])
            if problem and problem.status in (BLOCKED, RATE_LIMITED):
                break  # more requests would only make it worse

        found_jobs = list(jobs.values())
        if problem and found_jobs:
            return FetchResult(PARTIAL, found_jobs, f"Stopped early: {problem}")
        if problem:
            return FetchResult(problem.status, [], str(problem))
        if not found_jobs:
            return FetchResult(PARTIAL, [], "The board answered but returned no jobs")
        return FetchResult(SUCCESS, found_jobs)

    @abstractmethod
    def search(self, term: str, offset: int, limit: int) -> tuple[list[RawJob], str]:
        """Return (jobs, warning). Raise BoardError if nothing could be fetched."""

    @staticmethod
    def client(**kwargs: Any) -> httpx.Client:
        proxy = random.choice(settings.proxies) if settings.proxies else None
        if proxy and "://" not in proxy:
            proxy = f"http://{proxy}"
        return httpx.Client(proxy=proxy, timeout=30, follow_redirects=True, **kwargs)


class JobSpyAdapter(Adapter):
    """LinkedIn and Indeed, through the python-jobspy library."""

    def __init__(self, platform: str, site: str) -> None:
        self.platform, self.site = platform, site
        self.batch_size = 10 if site == "linkedin" else None  # LinkedIn's page size

    def search(self, term: str, offset: int, limit: int) -> tuple[list[RawJob], str]:
        from jobspy import scrape_jobs  # imported here because it loads pandas

        frame = scrape_jobs(
            site_name=[self.site],
            search_term=term,
            location=settings.search_location,
            country_indeed=settings.country_indeed,
            results_wanted=limit,
            offset=offset,
            hours_old=settings.hours_old,
            fetch_description=self.site == "linkedin" and settings.linkedin_fetch_description,
            proxies=settings.proxies or None,
            verbose=0,
        )
        # JobSpy does not raise when a board refuses it. It returns what it has and puts
        # the reason in attrs, so without this a blocked run would look like a success.
        error = str((frame.attrs.get("errors") or {}).get(self.site) or "")
        jobs = [job for row in frame.to_dict("records") if (job := self._convert(row))]
        if error and not jobs:
            raise BoardError(error_status(error), error[:200])
        return jobs, error

    @staticmethod
    def _convert(row: dict[str, Any]) -> RawJob | None:
        def text(name: str) -> str | None:
            value = row.get(name)
            return value.strip() or None if isinstance(value, str) else None

        def number(name: str) -> float | None:
            value = row.get(name)
            return float(value) if isinstance(value, (int, float)) and not math.isnan(value) else None

        title, url = text("title"), text("job_url")
        if not title or not url:
            return None
        posted = row.get("date_posted")
        return RawJob(
            title=title, company=text("company"), location=text("location"), url=url,
            description=text("description") or "",
            is_remote=row.get("is_remote") is True or "remote" in (text("location") or "").lower(),
            salary_min=number("min_amount"), salary_max=number("max_amount"),
            salary_interval=text("interval"), salary_currency=text("currency"),
            date_posted=posted if isinstance(posted, date) and posted == posted else None,
        )


class DiceAdapter(Adapter):
    """Dice, through the public job-search endpoint it runs for MCP clients. No key needed."""

    platform = "Dice"
    endpoint = "https://mcp.dice.com/mcp"
    _salary = re.compile(
        r"(?:(?P<cur>[A-Z]{3})|\$)?\s*\$?(?P<lo>\d[\d,]*(?:\.\d+)?)(?:\s*-\s*\$?(?P<hi>\d[\d,]*(?:\.\d+)?))?"
        r"\s*(?:per|/)\s*(?P<per>year|month|week|day|hour)", re.IGNORECASE)
    _interval = {"year": "yearly", "month": "monthly", "week": "weekly", "day": "daily", "hour": "hourly"}

    def search(self, term: str, offset: int, limit: int) -> tuple[list[RawJob], str]:
        window = "ONE" if settings.hours_old <= 24 else "THREE" if settings.hours_old <= 72 else "SEVEN"
        items: list[dict[str, Any]] = []
        page, pages = 1, 1
        page_size = min(limit, 100)
        with self.client() as client:
            while page <= pages and len(items) < limit:
                response = client.post(
                    self.endpoint,
                    headers={"Accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": page, "method": "tools/call", "params": {
                        "name": "search_jobs", "arguments": {
                            "keyword": term, "location": settings.search_location, "jobs_per_page": page_size,
                            "page_number": page, "posted_date": window, "sort": "datePosted"}}},
                )
                _check(response)
                body = self._payload(response.text)
                items += body.get("data") or []
                pages = (body.get("metadata") or {}).get("totalPages") or 1
                page += 1
        jobs = [job for item in items[:limit] if (job := self._convert(item))]
        return jobs, ""

    @staticmethod
    def _payload(text: str) -> dict[str, Any]:
        """Read the JSON-RPC reply, which arrives as plain JSON or as a server-sent event."""
        data = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
        reply = json.loads(data[-1] if data else text)
        result = reply.get("result") or {}
        if "error" in reply or result.get("isError"):
            detail = json.dumps(reply.get("error") or result.get("content"))[:200]
            raise BoardError(error_status(detail), f"Dice returned an error: {detail}")
        return result.get("structuredContent") or {}

    @classmethod
    def _convert(cls, item: dict[str, Any]) -> RawJob | None:
        title, url = item.get("title"), item.get("detailsPageUrl")
        if not title or not url:
            return None
        pay = cls._salary.search(item.get("salary") or "")
        low = float(pay["lo"].replace(",", "")) if pay else None
        return RawJob(
            title=title, company=item.get("companyName"),
            location=(item.get("jobLocation") or {}).get("displayName"),
            url=urlunsplit(urlsplit(url)._replace(query="")),  # drop tracking parameters
            description=(item.get("summary") or "").replace("\\'", "'"),
            is_remote=bool(item.get("isRemote")),
            salary_min=low,
            salary_max=float(pay["hi"].replace(",", "")) if pay and pay["hi"] else low,
            salary_interval=cls._interval[pay["per"].lower()] if pay else None,
            salary_currency=(pay["cur"] or "USD").upper() if pay else None,
            date_posted=_local_date(item.get("postedDate")),
        )


class MonsterAdapter(Adapter):
    """Monster. It has no public API and usually answers 403, which is reported as blocked.

    Set MONSTER_FEED_URL to use a licensed feed or third-party API instead. It is called
    with ?q=&location=&limit= and must return a JSON list (or {"jobs": [...]}) of
    schema.org JobPosting objects.
    """

    platform = "Monster"

    def search(self, term: str, offset: int, limit: int) -> tuple[list[RawJob], str]:
        if settings.monster_feed_url:
            headers = {"Authorization": f"Bearer {settings.monster_feed_key}"} if settings.monster_feed_key else {}
            with self.client(headers=headers) as client:
                response = client.get(settings.monster_feed_url, params={
                    "q": term, "location": settings.search_location, "limit": limit})
            _check(response)
            body = response.json()
            postings = body.get("jobs", []) if isinstance(body, dict) else body
        else:
            with self.client() as client:
                response = client.get("https://www.monster.com/jobs/search", params={
                    "q": term, "where": settings.search_location, "recency": "today"})
            _check(response)
            postings = self._json_ld(response.text)
        jobs = [job for item in postings if (job := self._convert(item))]
        return jobs[:limit], ""

    @classmethod
    def _json_ld(cls, page: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []

        def walk(node: Any) -> None:
            if isinstance(node, list):
                for child in node:
                    walk(child)
            elif isinstance(node, dict):
                if node.get("@type") == "JobPosting":
                    found.append(node)
                else:
                    for child in node.values():
                        walk(child)

        for tag in BeautifulSoup(page, "html.parser").find_all("script", type="application/ld+json"):
            try:
                walk(json.loads(tag.string or ""))
            except ValueError:
                continue
        return found

    @staticmethod
    def _convert(item: dict[str, Any]) -> RawJob | None:
        def first(value: Any) -> dict[str, Any]:
            value = value[0] if isinstance(value, list) and value else value
            return value if isinstance(value, dict) else {}

        def number(value: Any) -> float | None:
            try:
                return float(value)
            except (TypeError, ValueError):
                return None

        title, url = item.get("title"), item.get("url")
        if not title or not url:
            return None
        address = first(first(item.get("jobLocation")).get("address"))
        place = [address.get("addressLocality"), address.get("addressRegion")]
        remote = item.get("jobLocationType") == "TELECOMMUTE"
        salary = first(item.get("baseSalary"))
        amount = first(salary.get("value"))
        low = number(amount.get("minValue") or amount.get("value"))
        high = number(amount.get("maxValue") or amount.get("value"))
        unit = {"YEAR": "yearly", "MONTH": "monthly", "WEEK": "weekly", "DAY": "daily", "HOUR": "hourly"}
        has_pay = low is not None or high is not None
        return RawJob(
            title=title, company=first(item.get("hiringOrganization")).get("name"),
            location=", ".join(p for p in place if isinstance(p, str) and p) or ("Remote" if remote else None),
            url=url, is_remote=remote,
            description=BeautifulSoup(item.get("description") or "", "html.parser").get_text(" "),
            salary_min=low, salary_max=high,
            salary_interval=unit.get(str(amount.get("unitText", "YEAR")).upper()) if has_pay else None,
            salary_currency=(salary.get("currency") or "USD") if has_pay else None,
            date_posted=_local_date(item.get("datePosted")),
        )


def live_adapters() -> list[Adapter]:
    return [
        JobSpyAdapter("LinkedIn", "linkedin"),
        JobSpyAdapter("Indeed", "indeed"),
        DiceAdapter(),
        MonsterAdapter(),
    ]


def get_adapters() -> list[Adapter]:
    if settings.demo_mode:
        from demo_data import demo_adapters
        return demo_adapters()
    return live_adapters()
