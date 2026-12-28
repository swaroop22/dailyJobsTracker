import os
import sys
import tempfile
from pathlib import Path

os.environ.update(DEMO_MODE="false", SCHEDULER_ENABLED="false", REQUEST_DELAY_SECONDS="0", PROXIES="")
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="jobs-tracker-tests-")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "")
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest  # noqa: E402

import database  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    database.Base.metadata.drop_all(database.engine)
    database.init_db()
