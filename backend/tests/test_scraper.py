import json

import httpx
import pandas as pd
import pytest

import scraper
from scraper import DiceAdapter, JobSpyAdapter, MonsterAdapter


def frame(rows, error=None):
    result = pd.DataFrame(rows)
    result.attrs = {"errors": {"linkedin": error} if error else {}}
    return result


ROW = {"title": "Data Engineer", "job_url": "https://x/1", "company": "Acme", "location": "Austin, TX",
       "min_amount": float("nan"), "max_amount": float("nan"), "is_remote": False, "date_posted": None}


@pytest.mark.parametrize(("rows", "error", "status", "count"), [
    ([ROW], None, "success", 1),
    ([], "response status code 429 (blocked: use a proxy)", "rate_limited", 0),
    ([], "response status code 403 (blocked: use a proxy)", "blocked", 0),
    ([ROW], "response status code 429 (blocked: use a proxy)", "partial", 1),
    ([], None, "partial", 0),
])
def test_jobspy_errors_in_attrs_become_statuses(monkeypatch, rows, error, status, count):
    monkeypatch.setattr("jobspy.scrape_jobs", lambda **_: frame(rows, error))
    result = JobSpyAdapter("LinkedIn", "linkedin").fetch()
    assert (result.status, len(result.jobs)) == (status, count)


def test_crash_in_library_is_contained(monkeypatch):
    def boom(**_):
        raise RuntimeError("markup changed")
    monkeypatch.setattr("jobspy.scrape_jobs", boom)
    assert JobSpyAdapter("Indeed", "indeed").fetch().status == "error"


def test_linkedin_cutoff_costs_every_term_equally(monkeypatch):
    calls = []

    def fake(search_term, offset, **_):
        calls.append((search_term, offset))
        if len(calls) > 7:
            return frame([], "response status code 429 (blocked: use a proxy)")
        return frame([{**ROW, "job_url": f"https://x/{len(calls)}"}])
    monkeypatch.setattr("jobspy.scrape_jobs", fake)
    result = JobSpyAdapter("LinkedIn", "linkedin").fetch()
    assert (result.status, len(result.jobs)) == ("partial", 7)
    assert [term for term, _ in calls[:5]] == scraper.settings.search_terms
    assert {offset for _, offset in calls[:5]} == {0}


def use_transport(monkeypatch, handler):
    monkeypatch.setattr(scraper.Adapter, "client",
                        staticmethod(lambda **kw: httpx.Client(transport=httpx.MockTransport(handler), **kw)))


def test_dice_parses_event_stream(monkeypatch):
    item = {"title": "Java Developer", "companyName": "Acme", "summary": "we\\'re hiring",
            "detailsPageUrl": "https://www.dice.com/job-detail/1?utm_source=x", "isRemote": True,
            "jobLocation": {"displayName": "Austin, Texas, USA"}, "postedDate": "2026-12-28T01:49:14Z",
            "salary": "USD 145,642.00 - 166,750.00 per year"}
    body = {"result": {"structuredContent": {"data": [item], "metadata": {"totalPages": 1}}, "isError": False}}
    use_transport(monkeypatch, lambda _: httpx.Response(200, text=f"event: message\ndata: {json.dumps(body)}\n\n"))
    result = DiceAdapter().fetch()
    job = result.jobs[0]
    assert result.status == "success"
    assert (job.salary_min, job.salary_max, job.salary_interval) == (145642, 166750, "yearly")
    assert job.url == "https://www.dice.com/job-detail/1"
    assert job.date_posted.isoformat() == "2026-12-27"  # 01:49 UTC is the evening before in New York


def test_html_entities_are_decoded():
    job = scraper.RawJob(title="R&amp;D Engineer", company="Product &amp; Technology", location=None, url="https://x")
    assert (job.title, job.company) == ("R&D Engineer", "Product & Technology")


def test_dice_error_reply(monkeypatch):
    use_transport(monkeypatch, lambda _: httpx.Response(200, json={"error": {"message": "Rate limit exceeded"}}))
    assert DiceAdapter().fetch().status == "rate_limited"


def test_monster_403_is_blocked(monkeypatch):
    use_transport(monkeypatch, lambda _: httpx.Response(403))
    assert MonsterAdapter().fetch().status == "blocked"


def test_monster_json_ld(monkeypatch):
    posting = {"@type": "JobPosting", "title": "Python Developer", "url": "https://www.monster.com/job/1",
               "hiringOrganization": {"name": "Acme"}, "datePosted": "2026-12-27",
               "jobLocation": [{"address": {"addressLocality": "Austin", "addressRegion": "TX"}}],
               "baseSalary": {"currency": "USD", "value": {"minValue": 50, "maxValue": 60, "unitText": "HOUR"}}}
    html = f'<script type="application/ld+json">{json.dumps({"@type": "ItemList", "itemListElement": [posting]})}</script>'
    use_transport(monkeypatch, lambda _: httpx.Response(200, text=html))
    job = MonsterAdapter().fetch().jobs[0]
    assert (job.location, job.salary_max, job.salary_interval) == ("Austin, TX", 60, "hourly")
