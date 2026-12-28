import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import main
import pipeline
import scraper
from database import DailyCount, Job, local_day, transaction, utcnow
from scraper import FetchResult, RawJob


def job(title="Data Engineer", company="Acme", location="Austin, TX", url="https://x/1", **extra):
    return RawJob(title=title, company=company, location=location, url=url, **extra)


class Fake(scraper.Adapter):
    def __init__(self, platform, outcome):
        self.platform, self.outcome = platform, outcome

    def search(self, term, offset, limit):
        raise NotImplementedError

    def fetch(self):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def client():
    with TestClient(main.app) as test_client:
        yield test_client


def refresh(client):
    assert client.post("/api/refresh").status_code == 202
    for _ in range(100):
        run = client.get("/api/refresh").json()
        if run["status"] != "running" and not pipeline._run_lock.locked():
            return run
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_full_run_dedupes_and_survives_bad_boards(client, monkeypatch):
    monkeypatch.setattr(scraper, "get_adapters", lambda: [
        Fake("LinkedIn", FetchResult("success", [job(), job(title="Chef", url="https://x/9")])),
        Fake("Indeed", FetchResult("partial", [
            job(company="ACME Inc.", location="Austin, Texas, USA", url="https://y/1", salary_min=50.0,
                salary_max=60.0, salary_interval="hourly", salary_currency="USD"),
            job(title="100% Java Developer", is_remote=True, url="https://y/2")], "Stopped early")),
        Fake("Dice", RuntimeError("boom")),
        Fake("Monster", FetchResult("blocked", [], "HTTP 403")),
    ])
    run = refresh(client)
    assert (run["status"], run["new_jobs"]) == ("partial", 2)
    assert {p["platform"]: p["status"] for p in run["platforms"]} == {
        "LinkedIn": "success", "Indeed": "partial", "Dice": "error", "Monster": "blocked"}

    data = client.get("/api/jobs", params={"category": "Data Engineer"}).json()
    assert data["total"] == 1
    assert {s["platform"] for s in data["items"][0]["sources"]} == {"LinkedIn", "Indeed"}
    assert data["items"][0]["salary_max"] == 60  # filled in from the second board

    assert client.get("/api/jobs", params={"remote": True}).json()["total"] == 1
    assert client.get("/api/jobs", params={"platform": "LinkedIn"}).json()["total"] == 1
    assert client.get("/api/jobs", params={"q": "100%"}).json()["total"] == 1
    assert client.get("/api/jobs", params={"q": "%_%"}).json()["total"] == 0
    assert client.get("/api/jobs", params={"category": "Cobol"}).status_code == 422

    summary = client.get("/api/summary").json()
    assert (summary["total_24h"], summary["remote_pct"], summary["top_growing"]) == (2, 50, None)
    rows = {r["category"]: r for r in client.get("/api/breakdown").json()["rows"]}
    assert (rows["Data Engineer"]["LinkedIn"], rows["Data Engineer"]["Indeed"], rows["Data Engineer"]["unique"]) == (1, 1, 1)
    trend = client.get("/api/trend", params={"days": 7}).json()
    assert (trend[-1]["total"], trend[0]["total"]) == (2, None)

    # A second manual run right away is refused, to go easy on the boards.
    assert client.post("/api/refresh").status_code == 429


def test_failed_run_records_no_zero_day(client, monkeypatch):
    monkeypatch.setattr(scraper, "get_adapters", lambda: [
        Fake(p, FetchResult("blocked", [], "HTTP 403")) for p in scraper.PLATFORMS])
    assert refresh(client)["status"] == "failed"
    assert client.get("/api/trend", params={"days": 7}).json()[-1]["total"] is None
    assert client.get("/api/summary").json()["last_updated"] is None


def test_repeat_sighting_is_not_new_but_a_later_repost_is():
    now = utcnow()
    with transaction() as session:
        assert pipeline.ingest(session, "Indeed", [job()], now - timedelta(days=50))["new"] == 1
        assert pipeline.ingest(session, "Indeed", [job()], now - timedelta(days=49))["new"] == 0
        assert pipeline.ingest(session, "Indeed", [job(url="https://x/2")], now)["new"] == 1
        stored = session.scalars(select(Job)).one()
        assert stored.seen_day == local_day(now)
        assert [s.url for s in stored.sources] == ["https://x/2"]


def test_top_growing():
    import analytics
    today = local_day(utcnow())
    with transaction() as session:
        for offset, counts in ((1, (10, 10, 10, 10)), (0, (12, 9, 15, 10))):
            for category, count in zip(analytics.CATEGORIES, counts):
                session.add(DailyCount(day=today - timedelta(days=offset), platform="all", category=category, count=count))
        session.flush()
        top = analytics.top_growing(session)
    assert (top["category"], top["change_pct"]) == ("Java", 50.0)


def test_unsafe_links_are_dropped():
    with transaction() as session:
        assert pipeline.ingest(session, "Dice", [job(url="javascript:alert(1)")], utcnow())["new"] == 0
