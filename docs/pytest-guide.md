# pytest for FastAPI + Postgres: Setup Guide

This guide covers how to add tests to a FastAPI project that uses a real Postgres database: what to install, where each file goes and why it's named that way, how the pieces connect, and how to write and run tests. It uses this project's setup as the worked example, so it doubles as documentation for `tests/`. A cheat sheet is at the end.

Versions used here: pytest 9.2, FastAPI 0.168, SQLModel 0.0.50, Postgres 17.

**Contents**

1. [What you need](#1-what-you-need)
2. [Files and naming conventions](#2-files-and-naming-conventions)
3. [Configuration: `pyproject.toml`](#3-configuration-pyprojecttoml)
4. [Fixtures](#4-fixtures)
5. [`conftest.py`](#5-conftestpy)
6. [Getting a test database](#6-getting-a-test-database)
7. [Docker Compose: letting tests reach Postgres](#7-docker-compose-letting-tests-reach-postgres)
8. [VS Code integration](#8-vs-code-integration)
9. [Writing tests: examples](#9-writing-tests-examples)
10. [Running and debugging](#10-running-and-debugging)
11. [Common problems](#11-common-problems)
12. [Checklist for a new project](#12-checklist-for-a-new-project)
13. [Cheat sheet](#13-cheat-sheet)

---

## 1. What you need

| Piece | Why | How |
|---|---|---|
| **pytest** | Finds and runs tests, provides fixtures | `uv add --dev pytest` |
| **httpx** | `TestClient` uses it to send requests | Included in `fastapi[standard]`. Otherwise `uv add --dev httpx` |
| **A test database** | Tests empty tables, so they must never use your dev data | Section 6 |
| **A way to reach Postgres** | Tests run on your machine; Postgres runs in a container | Section 7 |

`--dev` puts pytest in the `dev` dependency group. Production images built with `uv sync --no-dev` (like this project's Dockerfile) don't include it.

There's no need for `pytest-asyncio` here. `TestClient` calls your app synchronously, even if routes are `async def`. You only need it to write `async def test_...` functions yourself.

---

## 2. Files and naming conventions

```
project/
├── pyproject.toml          # [tool.pytest.ini_options] lives here
├── main.py                 # app = FastAPI()
├── db.py
├── routes/ ...
├── model/ ...
├── .vscode/
│   └── settings.json       # optional: VS Code Testing panel
└── tests/
    ├── __init__.py         # empty; makes tests/ a package
    ├── conftest.py         # shared fixtures, loaded automatically
    ├── test_health.py
    ├── test_players.py     # one file per resource or feature
    ├── test_scores.py
    └── test_leaderboard.py
```

pytest finds things **by name**. Nothing registers tests or imports `conftest.py`. These names are the contract:

| What | Rule | Example |
|---|---|---|
| Test files | `test_*.py` (or `*_test.py`) | `test_scores.py` |
| Test functions | Start with `test` | `def test_retry_with_same_key_stores_once():` |
| Test classes (optional) | Start with `Test`, **no `__init__`** | `class TestRank:` with `def test_top_player(self):` |
| Shared fixtures | A file named exactly **`conftest.py`** | `tests/conftest.py` |

A function named `check_ties()` in `test_leaderboard.py` won't run. A file named `leaderboard_tests.py` won't be collected. There's no error in either case; pytest just doesn't see them.

**Name tests as sentences** describing the behavior: `test_same_key_different_body_is_409` reads like a requirement. When it fails, the name tells you what broke before you open the file.

**`conftest.py` scope:** fixtures in a `conftest.py` are available to every test in that folder **and its subfolders**. A larger project can have `tests/conftest.py` for shared fixtures and `tests/api/conftest.py` for ones only API tests need.

---

## 3. Configuration: `pyproject.toml`

pytest reads its own section from `pyproject.toml`:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]   # where to look for tests
pythonpath = ["."]      # add the project root to the import path
addopts = "-ra"         # flags added to every run
```

| Setting | What it does | Without it |
|---|---|---|
| `testpaths` | Only search `tests/` | pytest also searches `.venv/`, `docs/`, etc. Slower, and it may pick up other packages' tests |
| `pythonpath` | Lets tests run `from main import app` | `ModuleNotFoundError: No module named 'db'` when pytest is started from certain places, e.g. a test file outside the project. (This happened while writing this guide.) |
| `addopts = "-ra"` | Prints a short summary of every non-passing test at the end | You scroll up to find which tests failed |

Other settings worth knowing:

```toml
addopts = "-ra --strict-markers"   # error on misspelled @pytest.mark.names
markers = ["slow: takes more than a second"]
filterwarnings = ["error"]          # turn warnings into failures (strict; optional)
```

---

## 4. Fixtures

### What a fixture is

A fixture is a function that **prepares something a test needs**. A test asks for it by **naming it as a parameter**, and pytest runs the fixture and passes in the result:

```python
@pytest.fixture
def alice(create_player):
    return create_player("alice")

def test_alice_has_an_id(alice):      # pytest sees "alice" and runs the fixture
    assert alice["id"] == 1
```

It's the same idea as FastAPI's `Depends()`: you declare what you need, and the framework provides it.

### Setup and cleanup with `yield`

Code before `yield` is setup, and code after it is cleanup. Cleanup runs **even if the test fails**:

```python
@pytest.fixture
def db():
    with Session(engine) as session:   # setup
        yield session                  # the test runs here
    # the `with` block closes the session afterwards
```

This is the same pattern as `get_session` in `db.py`.

### Scope: how often a fixture runs

| `scope=` | Runs once per | Use for |
|---|---|---|
| `"function"` (default) | Test | Anything a test might change (sessions, data) |
| `"module"` | Test file | Expensive setup shared within one file |
| `"session"` | Whole test run | The app client, the engine, creating the database |

A fixture can only use fixtures of the **same or broader** scope. A `session` fixture can't depend on a `function` fixture.

### `autouse=True`: run without being asked

```python
@pytest.fixture(autouse=True)
def clean_tables(client):
    ...
```

This runs before **every** test in its `conftest.py`'s folder, even though no test names it. Use it for things every test needs, such as a clean database. Keep autouse fixtures few, because they're invisible when you read a test.

### Fixtures that use fixtures

Fixtures can take other fixtures as parameters. pytest works out the order:

```
test_retry_with_same_key_stores_once(client, create_player, db)
                                       │          │          └─ db
                                       │          └─ create_player ─► client
                                       └─ client (session scope: already running)
```

`clean_tables` takes `client` only to guarantee the app has started, and so created the tables, before it empties them. Asking for a fixture purely for its side effect is normal.

### Factory fixtures

When a test needs **several** of something, have the fixture return a function:

```python
@pytest.fixture
def create_player(client):
    def _create(alias: str) -> dict:
        response = client.post("/players", json={"alias": alias})
        assert response.status_code == 201, response.text
        return response.json()
    return _create

def test_ties(create_player):
    alice, bob = create_player("alice"), create_player("bob")
```

### Built-in fixtures worth knowing

| Fixture | What it does |
|---|---|
| `monkeypatch` | Temporarily replaces attributes, env vars or dict items, and undoes it after the test |
| `tmp_path` | A fresh temporary directory (`pathlib.Path`) per test |
| `capsys` | Captures `print()` output so you can assert on it |
| `caplog` | Captures log records |

List everything available with `uv run pytest --fixtures`.

---

## 5. `conftest.py`

This project's [tests/conftest.py](../tests/conftest.py) does four things, in this order. **The order matters.**

### Step 1: build the test database URL from `.env`

```python
_env = dotenv_values(".env")
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL") or (
    f"postgresql+psycopg://{_env['DB_USER']}:{_env['DB_PASS']}"
    f"@localhost:{_env.get('DB_HOST_PORT', '5432')}/{_env['DB_NAME']}_test"
)
```

- `leaderboard_test` isn't written anywhere as a literal name. It's `DB_NAME` + `_test`.
- The host is `localhost` because tests run on your machine (section 7).
- `TEST_DATABASE_URL` can override all of this, for example in CI.

### Step 2: a safety check, then create the database if needed

```python
if not _url.database.endswith("_test"):
    raise RuntimeError(...)
```

Every test empties the tables, so a misconfigured URL pointing at real data would be a disaster. This check makes that impossible.

```python
def _ensure_database():
    admin = create_engine(_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    ...  # CREATE DATABASE "leaderboard_test" if it doesn't exist
```

- `CREATE DATABASE` can't run inside a transaction, hence `AUTOCOMMIT`.
- You can't create a database while connected to it, so this connects to the built-in `postgres` database first.

### Step 3: set `DATABASE_URL`, then import the app

```python
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from db import engine    # noqa: E402
from main import app     # noqa: E402
```

`db.py` runs `create_engine(os.getenv("DATABASE_URL"))` **when it's first imported**. Setting the variable first means the app's own engine, startup hook and `get_session` all use the test database, with no other changes. If the imports came first, the engine would already exist, pointing at the wrong database (or at nothing).

`# noqa: E402` tells linters that the imports after other code are deliberate.

### Step 4: the fixtures

| Fixture | Scope | Purpose |
|---|---|---|
| `client` | session | `with TestClient(app)` starts the app once, which runs the startup hook (`create_all`) |
| `clean_tables` | function, autouse | `TRUNCATE player, score RESTART IDENTITY CASCADE` before each test |
| `db` | function | A session for setting up data or checking what was stored |
| `create_player` | function | Factory: create a player through the API |
| `add_score` | function | Factory: insert a score directly, with a controlled `created_at` |

`RESTART IDENTITY` resets ids to 1, so tests can rely on "the first player is id 1". `CASCADE` empties tables that reference these ones too.

**Why `add_score` bypasses the API:** the API always stamps `created_at` with "now", but tie tests need exact times ("bob scored first"). Setting up data directly in the database is fine. Test the API through the API, and use whatever is clearest for setup.

---

## 6. Getting a test database

There are three common strategies. This project uses the first.

### A. Separate database, emptied before each test (used here)

How it works: point the whole app at `x_test` through the environment (section 5), and `TRUNCATE` before each test.

- ✅ Tests the real code path, including `commit()`, rollbacks and unique constraints.
- ✅ Simple: no overrides, and the startup hook works unchanged.
- ✅ You can inspect leftover data after a failing test (`psql -d leaderboard_test`).
- ❌ `TRUNCATE` per test costs a few milliseconds. That's fine for hundreds of tests.

### B. `dependency_overrides`

FastAPI lets you swap a dependency for tests:

```python
@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()   # don't leak into other tests
```

This is the approach in the FastAPI and SQLModel docs. Use it when the app can't be pointed at another database through the environment. The catch: anything that doesn't go through `Depends(get_session)` still uses the real engine. In this project, that's the startup hook's `create_all`.

### C. Roll back after each test (fastest)

Each test runs inside a transaction that's rolled back at the end, so nothing is ever stored:

```python
@pytest.fixture
def session():
    connection = engine.connect()
    transaction = connection.begin()
    with Session(bind=connection, join_transaction_mode="create_savepoint") as s:
        yield s
    transaction.rollback()
    connection.close()
```

Combine it with B (override `get_session` to return this session). `join_transaction_mode="create_savepoint"` turns the app's `commit()` and `rollback()` calls into savepoints, so code that catches `IntegrityError` and rolls back still works. This was checked against this project's duplicate-alias 409.

- ✅ Very fast, with no cleanup step.
- ❌ More moving parts, and the data is gone, so you can't inspect it after a failure.
- ❌ Doesn't suit tests that need real concurrent transactions.

**Recommendation:** start with A. Move to C only if the suite gets slow.

### Never use SQLite for a Postgres app's tests

It's tempting (an in-memory database, no setup), but this project relies on Postgres-only features: `DISTINCT ON`, window functions and real constraint behavior. Tests passing on SQLite would prove little.

---

## 7. Docker Compose: letting tests reach Postgres

Inside Compose, containers reach each other by service name (`db:5432`). Your machine isn't on that network. To let tests running on your machine connect, publish the port:

```yaml
# postgres.yaml (pulled into compose.yaml via `include:`)
services:
  db:
    ports:
      - "127.0.0.1:${DB_HOST_PORT:-5432}:5432"
```

- `127.0.0.1:` makes it reachable from your machine only, not from others on your network.
- `${DB_HOST_PORT:-5432}` means: use `DB_HOST_PORT` from `.env` if set, otherwise 5432. Set it if a local Postgres already uses 5432.
- Apply it with `docker compose up -d db`. The container is recreated, and the data survives in its volume.

| Code runs in | Connects to |
|---|---|
| The api container | `db:5432` |
| Your machine (tests, psql, GUI clients) | `localhost:5432` |

**Why not run tests inside the api container?** You can (`docker compose exec api pytest`), but the image is built `--no-dev`, so you'd need pytest in it, and you lose the VS Code Testing panel and debugger. Running on your machine is simpler.

---

## 8. VS Code integration

Optional, but it gives you a Testing panel (beaker icon) where you can run or debug one test with a click.

```jsonc
// .vscode/settings.json: settings for this project only
{
  "python.defaultInterpreterPath": "${workspaceFolder}/.venv/bin/python",
  "python.testing.pytestEnabled": true,
  "python.testing.unittestEnabled": false,
  "python.testing.cwd": "${workspaceFolder}"
}
```

| Setting | Why |
|---|---|
| `defaultInterpreterPath` | Use uv's `.venv`, where pytest and your packages are installed |
| `pytestEnabled` / `unittestEnabled` | Discover tests with pytest, not Python's built-in unittest |
| `cwd` | Run from the project root, because `conftest.py` reads `.env` by relative path |

`settings.json` holds editor settings. `launch.json` holds debugger setups (like "Attach to API (Docker)"). They're separate files.

**Debugging a test:** set a breakpoint in a test **or in your app code**, then right-click the test → *Debug Test*. The app runs in the same process as the test, so breakpoints in routes are hit directly, with no Docker attach needed.

---

## 9. Writing tests: examples

### The shape of a test: arrange, act, assert

```python
def test_tie_goes_to_whoever_scored_first(client, create_player, add_score):
    # Arrange: set up the situation
    alice, bob = create_player("alice"), create_player("bob")
    add_score(alice["id"], 500, minutes=10)
    add_score(bob["id"], 500, minutes=0)

    # Act: do the one thing being tested
    rows = client.get("/leaderboard").json()

    # Assert: check the outcome
    assert [r["alias"] for r in rows] == ["bob", "alice"]
```

Test one behavior per test. If the name needs "and", consider splitting it.

### Asserting on a response

```python
response = client.post("/players", json={"alias": "alice"})

assert response.status_code == 201, response.text   # the message shows the body on failure
assert response.json() == {"id": 1, "alias": "alice"}
assert response.json()["alias"] == "alice"
assert "id" in response.json()
```

Adding `, response.text` to a status check is the most useful habit here. When a request unexpectedly returns 422, the failure message shows why.

### Checking what was stored

The response can say one thing while the database says another. For writes, check both:

```python
def count_scores(db) -> int:
    return db.exec(select(func.count()).select_from(Score)).one()

def test_retry_with_same_key_stores_once(client, create_player, db):
    ...
    assert count_scores(db) == 1
```

### Many inputs, one test: `parametrize`

```python
@pytest.mark.parametrize(
    "body, status",
    [
        ({"player_id": 999, "value": 10}, 404),
        ({"player_id": 1, "value": -1}, 422),
        ({"player_id": 1, "value": 5001}, 422),
    ],
)
def test_invalid_score_is_rejected(client, create_player, body, status):
    create_player("alice")
    assert client.post("/scores", json=body).status_code == status
```

Each tuple becomes its own test, with its own pass or fail: `test_invalid_score_is_rejected[body0-404]`, and so on. To get readable names, add `ids=["unknown player", "negative", "too big"]`.

### Headers and query parameters

```python
client.post("/scores", json=body, headers={"Idempotency-Key": "abc-123"})
client.get("/leaderboard", params={"limit": 3, "offset": 6})   # same as ?limit=3&offset=6
```

### Fixtures for shared scenarios

When several tests need the same data, make it a fixture:

```python
@pytest.fixture
def five_players(create_player, add_score):
    """p1 (500) > p2 (400) > p3 (300) > p4 (200) > p5 (100)."""
    ids = {}
    for n, value in enumerate([500, 400, 300, 200, 100], start=1):
        player = create_player(f"p{n}")
        add_score(player["id"], value)
        ids[f"p{n}"] = player["id"]
    return ids

def test_top_player_has_nobody_above(client, five_players):
    body = client.get(f"/players/{five_players['p1']}/rank").json()
    assert body["above"] == []
```

A fixture used by only one file can live in that file. Move it to `conftest.py` once a second file needs it.

### Expecting an exception: `pytest.raises`

For code called directly, not through HTTP:

```python
from pydantic import ValidationError
from model.score import ScoreCreate

def test_score_create_rejects_out_of_range():
    with pytest.raises(ValidationError):
        ScoreCreate(player_id=1, value=99999)
```

Through `TestClient`, an `HTTPException` becomes a response with a status code, so assert on `status_code` instead.

### Faking a hard-to-reproduce situation: `monkeypatch`

Some paths, such as a race between two requests, are hard to trigger for real. `monkeypatch` swaps a function for the length of one test:

```python
import routes.score as score_routes

def test_race_on_same_key_replays_instead_of_409(client, create_player, monkeypatch):
    ...  # first POST stores the score
    real_replay = score_routes._replay
    calls = {"n": 0}

    def replay_that_misses_once(*args):
        calls["n"] += 1
        return None if calls["n"] == 1 else real_replay(*args)

    monkeypatch.setattr(score_routes, "_replay", replay_that_misses_once)
    retry = client.post("/scores", json=body, headers=headers)

    assert retry.status_code == 200
```

**Patch where the name is looked up**, not where it's defined. `create_score` looks up `_replay` in the `routes.score` module, so that's what gets patched. The patch is undone automatically after the test.

Other uses:
```python
monkeypatch.setenv("FEATURE_FLAG", "1")
monkeypatch.setattr("routes.score.datetime", FakeDatetime)   # dotted-path form
```

### Skipping and expected failures

```python
@pytest.mark.skip(reason="waiting on D7")
def test_something(): ...

@pytest.mark.xfail(reason="known bug: rank neighbors reversed")
def test_middle_player_has_two_neighbors_each_side(...): ...
```

`xfail` is useful for writing a test for a known bug before fixing it. It reports `XPASS` once the fix lands, as a reminder to remove the marker.

### What to test

Focus on behavior someone depends on, and on edge cases:
- **Every rule in DECISIONS.md:** ties, tie-breaks, best score per player, idempotency.
- **Boundaries:** the first and last items, empty results, limits such as `0`, `1`, the maximum, and one past the maximum.
- **Every error status the API promises:** 404, 409, 422. "Never a 500" is a testable claim.
- **Anything that broke before:** a bug fix should come with a test that fails without it.

Don't test FastAPI or Pydantic themselves (for example, that a missing required field gives 422 everywhere). One representative test per model is enough.

---

## 10. Running and debugging

```
uv run pytest                                   # everything
uv run pytest tests/test_players.py             # one file
uv run pytest tests/test_players.py::test_create_player    # one test
uv run pytest -k "tie"                          # tests whose name contains "tie"
uv run pytest -k "rank and not unknown"         # boolean expressions work
uv run pytest -x                                # stop at the first failure
uv run pytest --lf                              # rerun only last run's failures
uv run pytest -v                                # one line per test
uv run pytest -s                                # show print() output
uv run pytest --pdb                             # open the debugger at a failure
```

Reading a failure:

```
>       assert aliases(body["above"]) == ["p1", "p2"]
E       AssertionError: assert ['p4', 'p5'] == ['p1', 'p2']
E         At index 0 diff: 'p4' != 'p1'

tests/test_players.py:67: AssertionError
```

- `>` marks the failing line.
- `E` lines show both sides. pytest rewrites plain `assert` statements to show the actual values, so you don't need special assertion methods.
- The last line is the file and line number.

Look at the test database after a failure. The data from the last test is still there, because cleanup runs **before** each test, not after:

```
docker compose exec db psql -U app -d leaderboard_test
```

---

## 11. Common problems

| Symptom | Cause | Fix |
|---|---|---|
| `collected 0 items` | File or function names don't match `test_*` | Rename them (section 2) |
| `fixture 'xyz' not found` | Typo, or the fixture is in a `conftest.py` that doesn't cover this folder | Check the name; `pytest --fixtures` lists what's available |
| `ModuleNotFoundError: No module named 'db'` | The project root isn't on the import path | `pythonpath = ["."]` in `pyproject.toml` |
| `connection refused` on localhost:5432 | The db port isn't published, or the container is down | Section 7; `docker compose ps` |
| Tests pass alone but fail together | Data left over from another test | Make sure `clean_tables` (or a rollback) runs for every test |
| Tests modified dev data | The test URL pointed at the dev database | The `_test` safety check in `conftest.py`; never remove it |
| `KeyError: 'DB_USER'` in conftest | Ran from a folder without `.env` | Run from the project root (or set `python.testing.cwd`) |
| New column missing in test db | `create_all` doesn't alter existing tables | `docker compose exec db psql -U app -d postgres -c 'DROP DATABASE leaderboard_test'`; it's recreated on the next run |
| A test passes but shouldn't | The assert doesn't check what you think, or never runs | Make it fail on purpose once (break the code, or flip the expected value) |
| `ScopeMismatch` | A `session` fixture asks for a `function` fixture | Widen the dependency's scope or narrow the fixture's |

---

## 12. Checklist for a new project

1. `uv add --dev pytest`. Add `httpx` too, if not using `fastapi[standard]`.
2. Add `[tool.pytest.ini_options]` with `testpaths`, `pythonpath` and `addopts` to `pyproject.toml`.
3. Make sure the app reads its database URL **from the environment** (`os.getenv("DATABASE_URL")`) rather than hard-coding it.
4. Publish the db port to `127.0.0.1` in Compose.
5. Create `tests/__init__.py` (empty) and `tests/conftest.py`:
   - Build a `..._test` URL, with the safety check
   - Create the database if missing
   - Set `DATABASE_URL`, **then** import the app
   - Fixtures: `client` (session scope), `clean_tables` (autouse), `db`, plus factories
6. Write `test_health.py` first, as a smoke test that proves the setup works.
7. Optional: `.vscode/settings.json` for the Testing panel.
8. Add a test for each rule in your decisions doc and each error status your API promises.

---

## 13. Cheat sheet

### Commands

| Command | Does |
|---|---|
| `uv run pytest` | Run all tests |
| `uv run pytest path/test_x.py::test_name` | Run one test |
| `-k "expr"` | Filter by name (`and`, `or`, `not`) |
| `-x` | Stop at first failure |
| `--lf` / `--ff` | Only last failures / last failures first |
| `--sw` | Stepwise: stop at a failure, resume from it next run |
| `-v` / `-q` | More / less output |
| `-s` | Don't capture `print()` |
| `-l` | Show local variables in tracebacks |
| `--pdb` | Drop into the debugger on failure |
| `--durations=5` | Show the 5 slowest tests |
| `--fixtures` | List available fixtures |
| `--collect-only` | List tests without running them |

### Names pytest looks for

| Thing | Pattern |
|---|---|
| Test file | `test_*.py` |
| Test function | `test_*` |
| Test class | `Test*` (no `__init__`) |
| Shared fixtures | `conftest.py` |
| Config | `[tool.pytest.ini_options]` in `pyproject.toml` |

### Fixtures

```python
@pytest.fixture                          # runs per test
@pytest.fixture(scope="session")         # once per run ("module" = once per file)
@pytest.fixture(autouse=True)            # every test, without being named

@pytest.fixture
def thing():
    setup()
    yield value                          # the test runs here
    cleanup()                            # runs even if the test fails

@pytest.fixture
def make_thing():                        # factory
    def _make(arg): ...
    return _make
```

### Markers

```python
@pytest.mark.parametrize("a, b", [(1, 2), (3, 4)], ids=["small", "big"])
@pytest.mark.skip(reason="...")
@pytest.mark.skipif(condition, reason="...")
@pytest.mark.xfail(reason="known bug")
```

### Assertions

```python
assert response.status_code == 201, response.text
assert response.json() == {"id": 1, "alias": "alice"}
assert [r["alias"] for r in rows] == ["bob", "alice"]
assert value == pytest.approx(0.3)                 # floats
with pytest.raises(ValueError, match="too big"):   # exceptions (match = regex)
    do_thing()
```

### `TestClient`

```python
client.get("/path", params={"limit": 10})
client.post("/path", json={...}, headers={"Idempotency-Key": "k"})
client.patch("/path/1", json={...})
client.delete("/path/1")

response.status_code    response.json()    response.text    response.headers
```

### `monkeypatch`

```python
monkeypatch.setattr(module, "name", replacement)    # patch where it's looked up
monkeypatch.setenv("VAR", "value")
monkeypatch.delenv("VAR", raising=False)
```

### This project

```
uv run pytest                                          # run tests (db container must be up)
docker compose up -d db                                # start just the database
docker compose exec db psql -U app -d leaderboard_test # inspect test data
docker compose exec db psql -U app -d postgres -c 'DROP DATABASE leaderboard_test'   # reset after model changes
```
