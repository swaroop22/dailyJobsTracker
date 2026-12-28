"""Scrape once and update the JSON files. GitHub Actions runs this every day.

    python run_once.py ../data scheduled
"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
from pathlib import Path

# A throwaway database: the JSON files are what is kept. Set before config is imported.
os.environ["DEMO_MODE"] = "false"
os.environ["DATABASE_URL"] = ""
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="jobs-tracker-")

import json_store  # noqa: E402
import pipeline  # noqa: E402
from database import init_db, transaction  # noqa: E402


def main(folder: Path, trigger: str) -> int:
    init_db()
    with transaction() as session:
        json_store.load(session, folder)
    try:
        pipeline.start_run(trigger)
    except pipeline.RefreshTooSoon as exc:
        print(exc)
        return 0
    pipeline.wait_until_idle()
    with transaction() as session:
        json_store.save(session, folder)
        run = json_store.analytics.latest_run(session)
    print(f"Run {run['id']}: {run['status']}, {run['new_jobs']} new jobs")
    for board in run["platforms"]:
        print(f"  {board['platform']}: {board['status']} {board.get('message', '')}")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    sys.exit(main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "manual"))
