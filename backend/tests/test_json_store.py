from datetime import timedelta

import analytics
import database
import json_store
import pipeline
from database import ScrapeRun, local_day, transaction, utcnow
from scraper import RawJob


def snapshot(folder):
    return {path.relative_to(folder): path.read_text() for path in folder.rglob("*.json")}


def view(session):
    return (analytics.summary(session), analytics.breakdown(session, None), analytics.trend(session, 7),
            analytics.latest_run(session),
            analytics.list_jobs(session, q="", category=None, platform=None, remote=None, location="",
                                sort="newest", page=1, page_size=100))


def test_round_trip_and_later_runs(tmp_path):
    now = utcnow().replace(microsecond=0)
    job = RawJob(title="Data Engineer", company="Café & Co", location="Austin, TX", url="https://x/1",
                 salary_min=100000, salary_max=120000, salary_interval="yearly", salary_currency="USD")
    with transaction() as session:
        pipeline.ingest(session, "Dice", [job], now - timedelta(days=1))
        pipeline.snapshot_day(session, local_day(now - timedelta(days=1)))
        pipeline.ingest(session, "Indeed", [job, RawJob("Java Developer", "Acme", None, "https://x/2")], now)
        pipeline.snapshot_day(session, local_day(now))
        session.add(ScrapeRun(trigger="scheduled", status="partial", started_at=now, finished_at=now, new_jobs=1,
                              platforms={"Dice": {"status": "success", "found": 1}}))
        session.flush()
        before = view(session)
        json_store.save(session, tmp_path)
    files = snapshot(tmp_path)
    assert len(files) == 4  # meta, counts, and a jobs file for each of the two days

    database.Base.metadata.drop_all(database.engine)
    database.init_db()
    with transaction() as session:
        json_store.load(session, tmp_path)
        session.flush()
        assert view(session) == before
        json_store.save(session, tmp_path)
        assert snapshot(tmp_path) == files  # unchanged data makes no diff in git
        # The next run still recognizes the job, and new rows do not reuse an id.
        assert pipeline.ingest(session, "Monster", [job], now)["new"] == 0
        assert pipeline.ingest(session, "Dice", [RawJob("Python Developer", "Acme", None, "https://x/3")], now)["new"] == 1


def test_empty_folder(tmp_path):
    with transaction() as session:
        json_store.load(session, tmp_path)
        json_store.save(session, tmp_path)
    assert analytics is not None and (tmp_path / "meta.json").exists()
