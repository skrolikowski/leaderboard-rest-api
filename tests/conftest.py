"""Shared test setup.

Tests run on your Mac (`uv run pytest`) against a separate `<DB_NAME>_test`
database in the Compose Postgres container, so your dev data is never touched.

How the app is pointed at the test database: db.py reads DATABASE_URL when it
is first imported, so we set that variable *before* importing anything from
the app. The app's own engine, startup hook (create_all) and get_session then
all use the test database, and no dependency override is needed.
"""
import os
from datetime import UTC, datetime, timedelta

from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

# ── 1. Work out the test database URL ────────────────────────────────────────
_env = dotenv_values(".env")
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL") or (
    f"postgresql+psycopg://{_env['DB_USER']}:{_env['DB_PASS']}"
    f"@localhost:{_env.get('DB_HOST_PORT', '5432')}/{_env['DB_NAME']}_test"
)
_url = make_url(TEST_DATABASE_URL)

# Every test empties the tables. Refuse to run against anything that isn't
# clearly a test database.
if not _url.database.endswith("_test"):
    raise RuntimeError(f"Refusing to run tests against {_url.database!r}: name must end in _test")


# ── 2. Create the test database if it doesn't exist yet ──────────────────────
def _ensure_database() -> None:
    # CREATE DATABASE can't run inside a transaction, hence AUTOCOMMIT, and it
    # must be issued while connected to a *different* database.
    admin = create_engine(_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": _url.database}
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{_url.database}"'))
    admin.dispose()


_ensure_database()
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

# ── 3. Only now import the app (db.py reads DATABASE_URL on import) ──────────
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session  # noqa: E402

from db import engine  # noqa: E402
from main import app  # noqa: E402
from model.score import Score  # noqa: E402


# ── Fixtures ─────────────────────────────────────────────────────────────────
@pytest.fixture(scope="session")
def client():
    """One TestClient for the whole run. `with` runs the app's startup hook,
    which creates the tables in the test database."""
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def clean_tables(client):
    """Empty every table before each test, and restart ids at 1, so each test
    starts from a known state. Depends on `client` so tables exist first."""
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE player, score RESTART IDENTITY CASCADE"))


@pytest.fixture
def db():
    """A session for setting up data directly or checking what was stored."""
    with Session(engine) as session:
        yield session


@pytest.fixture
def create_player(client):
    """Create a player through the API and return the JSON body.

        alice = create_player("alice")
    """
    def _create(alias: str) -> dict:
        response = client.post("/players", json={"alias": alias})
        assert response.status_code == 201, response.text
        return response.json()
    return _create


# A fixed point in time, so tests can control score order precisely.
T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def add_score(db):
    """Insert a score directly in the database, with full control over
    `created_at` (the API always uses "now"). Ties are decided by created_at,
    so tie tests need this.

        add_score(alice["id"], 100)              # created_at = T0
        add_score(bob["id"], 100, minutes=5)     # 5 minutes after T0
    """
    def _add(player_id: int, value: int, minutes: int = 0) -> Score:
        score = Score(player_id=player_id, value=value, created_at=T0 + timedelta(minutes=minutes))
        db.add(score)
        db.commit()
        db.refresh(score)
        return score
    return _add
