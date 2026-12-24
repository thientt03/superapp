import os
import tempfile

import pytest

_url = os.environ.get("TEST_DATABASE_URL")
if not _url:
    pytest.exit("Cần TEST_DATABASE_URL, chạy: docker compose up -d postgres")
os.environ["DATABASE_URL"] = _url
os.environ["SEED_DEMO"] = "1"
os.environ.setdefault("PHOTO_DIR", tempfile.mkdtemp(prefix="superapp-photos-"))


@pytest.fixture(autouse=True)
def clean_tasks():
    from app import db

    with db.pool().connection() as conn:
        conn.execute("TRUNCATE tasks RESTART IDENTITY")
        conn.execute("TRUNCATE attendance_logs, attendance_explanations, site_assignments, employee_devices RESTART IDENTITY")
        conn.execute("DELETE FROM work_sites WHERE id > 1")
        conn.execute("TRUNCATE approval_requests, approval_flow_steps RESTART IDENTITY CASCADE")
        conn.execute("TRUNCATE inbox_conversations, notifications RESTART IDENTITY CASCADE")
        conn.execute("TRUNCATE style_examples RESTART IDENTITY")
        conn.execute("UPDATE agent_settings SET style_guide = ''")
