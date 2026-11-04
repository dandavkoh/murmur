import os
import tempfile
from pathlib import Path

# Must be set before app.main is imported (it builds the app at import time).
_TMP = Path(tempfile.mkdtemp(prefix="murmur-tests-"))
os.environ.update(
    SESSION_SECRET="test-secret-test-secret-test-secret-1234",
    AUTH_MODE="dev",
    WORKER_ENABLED="false",  # worker tests start it explicitly
    DEV_USERS="alice:alice,bob:bob",
    DATABASE_URL=f"sqlite:///{_TMP / 'test.db'}",
    DATA_DIR=str(_TMP / "data"),
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

from app import auth  # noqa: E402
from app.db import get_engine  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture
def client():
    """App with migrated DB; all rows and the login throttle are reset after each test."""
    with TestClient(create_app(), base_url="http://localhost") as c:
        yield c
    with Session(get_engine()) as s:
        for table in reversed(SQLModel.metadata.sorted_tables):
            s.execute(table.delete())
        s.commit()
    auth.login_throttle._state.clear()


def login(client: TestClient, username: str = "alice", password: str | None = None):
    return client.post(
        "/api/auth/login", json={"username": username, "password": password or username}
    )
