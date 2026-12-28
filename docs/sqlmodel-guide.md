# SQLModel Guide (for someone who already knows SQL)

This guide explains how SQLModel works in this project, how to turn SQL you already know into SQLModel queries, and how to seed the database. Every example uses this project's `Player` and `Score` models and was run against the project's database (SQLModel 0.0.50, Postgres 17).

For how the models were first set up, see Phase 8 of [project-setup-guide.md](project-setup-guide.md). This guide goes further.

**Contents**

1. [The mental model](#1-the-mental-model)
2. [Models](#2-models)
3. [Engine and session](#3-engine-and-session)
4. [Reading data: SQL → SQLModel](#4-reading-data-sql--sqlmodel)
5. [Objects vs rows (the source of most 500s)](#5-objects-vs-rows-the-source-of-most-500s)
6. [Writing data](#6-writing-data)
7. [Relationships](#7-relationships)
8. [Trying queries before writing code](#8-trying-queries-before-writing-code)
9. [Seeding the database](#9-seeding-the-database)
10. [Common errors](#10-common-errors)
11. [Practice](#11-practice)

---

## 1. The mental model

SQLModel isn't its own ORM. It's a thin layer that joins two libraries:

| Library | What it does | Where you see it |
|---|---|---|
| **Pydantic** | Validates data and turns it into or out of JSON | Request bodies, `response_model`, `Field(ge=0)` |
| **SQLAlchemy** | Maps classes to tables and builds SQL | `table=True`, `select()`, `Session`, `func`, `.join()` |

One SQLModel class can be both at once, which is the main selling point. Day to day, though, **almost everything you do with queries is SQLAlchemy**. When you search for "how do I do X in SQLModel" and find nothing, search for "SQLAlchemy 2.0 X" instead. The answer will work here.

```
HTTP request ──► Pydantic model (PlayerCreate)    validates input
                       │
                       ▼
                 Table model (Player)  ◄──► Session ◄──► Postgres
                       │
                       ▼
HTTP response ◄── Pydantic model (PlayerPublic)   shapes output
```

---

## 2. Models

### `class X(SQLModel)` is inheritance

```python
class LeaderboardEntry(SQLModel):
    ...
```

`SQLModel` here isn't a parameter. It's the **base class**, and inheriting from it is what makes `LeaderboardEntry` a Pydantic model that FastAPI can validate and turn into JSON. Without it you'd have a plain class that FastAPI can't use as a `response_model`.

### Table models vs data models

The difference is `table=True`:

```python
class Player(PlayerBase, table=True):    # a real table: Postgres has `player`
    id: int | None = Field(default=None, primary_key=True)

class PlayerPublic(PlayerBase):          # only a shape for JSON, no table
    id: int
```

| | `table=True` | No `table=True` |
|---|---|---|
| Has a database table | Yes | No |
| Can be passed to `session.add()` or used in `select()` | Yes | No |
| **Validates on creation** | **No** | Yes |
| Typical use | Storage | Request bodies, responses, query results |

The "validates" row catches people out. In this project:

```python
Score(player_id=1, value=99999)        # accepted, even though value has le=5000
ScoreCreate(player_id=1, value=99999)  # raises ValidationError
```

Table models skip validation for performance. That's why routes take a `ScoreCreate` (which validates) and only then build a `Score`. If you build table models yourself, for example in `seed.py`, nothing checks your values.

### The "multiple models" pattern used here

```python
class ScoreBase(SQLModel):                 # fields every version shares
    player_id: int = Field(foreign_key="player.id")
    value: int = Field(index=True, ge=0, le=5000)

class Score(ScoreBase, table=True):        # the table: adds db-only fields
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    player: Player = Relationship(back_populates="scores")
    idempotency_key: str | None = Field(default=None, unique=True)

class ScoreCreate(ScoreBase):              # what a client may send
    pass

class ScorePublic(ScoreBase):              # what a client gets back
    id: int
    player: PlayerPublic
    created_at: datetime
```

Each model answers a different question:
- **`Score`**: what's stored?
- **`ScoreCreate`**: what may a client set? (Not `id`, not `created_at`.)
- **`ScorePublic`**: what may a client see? (Not `idempotency_key`.)

A model like `LeaderboardEntry` follows a fourth rule: **its shape is whatever your query returns**. It doesn't have to look like any table.

### `Field()` options you'll use

| Option | Effect | Applies to |
|---|---|---|
| `primary_key=True` | `PRIMARY KEY` | Database |
| `foreign_key="player.id"` | `REFERENCES player(id)` (uses the table name, not the class name) | Database |
| `index=True` | `CREATE INDEX` | Database |
| `unique=True` | `UNIQUE` constraint | Database |
| `default=...` / `default_factory=...` | Python-side default | Both |
| `ge=`, `le=`, `max_length=` | Validation rules | Pydantic only |

Table names come from the lowercased class name: `Player` → `player`, `Score` → `score`. Override this with `__tablename__ = "players"`.

---

## 3. Engine and session

From [db.py](../db.py):

```python
engine = create_engine(db_url)          # one per app: a connection pool

def get_session():
    with Session(engine) as session:    # one per request
        yield session                   # closed automatically afterwards
```

- **Engine**: created once. It holds the connection pool and knows the database URL.
- **Session**: short-lived. It's a unit of work: it tracks the objects you load or add, and sends changes when you `commit()`.

In SQL terms, a session is roughly an open transaction plus a cache of the rows you've touched.

### Running queries

```python
session.exec(statement)   # runs a select() or text(), returns a result
session.get(Player, 5)    # fetch by primary key, returns None if missing
```

The result of `exec()` has several ways to read it:

| Method | Returns | When there are 0 rows | When there are 2+ rows |
|---|---|---|---|
| `.all()` | A list | `[]` | All of them |
| `.first()` | The first row | `None` | The first one |
| `.one()` | Exactly one row | Raises | Raises |
| `.one_or_none()` | The row or `None` | `None` | Raises |

Use `.one_or_none()` when "more than one" would be a bug, as in `_replay()` looking up an idempotency key.

---

## 4. Reading data: SQL → SQLModel

A statement is built by chaining methods, the same way you'd write the SQL clauses. Nothing runs until `session.exec()`.

### Translation table

| SQL | SQLModel |
|---|---|
| `SELECT * FROM score` | `select(Score)` |
| `SELECT player_id, value FROM score` | `select(Score.player_id, Score.value)` |
| `value AS score` | `Score.value.label("score")` |
| `WHERE value > 100` | `.where(Score.value > 100)` |
| `WHERE a AND b` | `.where(a, b)` or `.where(a).where(b)` |
| `WHERE a OR b` | `.where(or_(a, b))` (`from sqlmodel import or_`) |
| `WHERE id IN (1, 2)` | `.where(col(Player.id).in_([1, 2]))` |
| `WHERE alias LIKE 'seed-%'` | `.where(col(Player.alias).startswith("seed-"))` |
| `WHERE key IS NULL` | `.where(Score.idempotency_key == None)` (or `col(...).is_(None)`) |
| `ORDER BY value DESC, created_at` | `.order_by(Score.value.desc(), Score.created_at)` |
| `LIMIT 10 OFFSET 20` | `.limit(10).offset(20)` |
| `JOIN player ON ...` | `.join(Player)` (the `ON` comes from the foreign key) |
| `JOIN x ON <explicit>` | `.join(x, x.c.player_id == Player.id)` |
| `count(*)`, `max(value)` | `func.count()`, `func.max(Score.value)` |
| `GROUP BY ... HAVING ...` | `.group_by(...).having(...)` |
| `DISTINCT ON (player_id)` | `.ext(distinct_on(Score.player_id))` (Postgres only, see below; vs GROUP BY: [One row per group](#one-row-per-group-group-by-vs-distinct-on-vs-row_number)) |
| `row_number() OVER (PARTITION BY ...)` | `func.row_number().over(partition_by=..., order_by=...)` |
| A subquery used as a table (`FROM (SELECT ...)`) | `.subquery()`, then use `sq.c.column_name` |
| A subquery used as one value (`WHERE pos = (SELECT pos ...)`) | `.scalar_subquery()` (see [Subqueries in detail](#subqueries-in-detail)) |
| `WITH best AS (...)` | `.cte("best")`, then use `best.c.column_name` |
| `rank() OVER (ORDER BY ...)` | `func.rank().over(order_by=...)` |

**What `col()` is for:** `Player.alias` is typed as a plain `str` for your editor's sake, so the editor complains about `.in_()` or `.startswith()` on it. Wrapping it in `col(Player.alias)` tells the editor it's a column. It works the same at runtime either way. `col()` only accepts real columns, not label names: `col("best")` raises an error.

**`DISTINCT ON`:** in SQLAlchemy 2.1 (what this project uses), the older `.distinct(Score.player_id)` still works but prints a deprecation warning. Use the Postgres extension instead:

```python
from sqlalchemy.dialects.postgresql import distinct_on
select(Score.player_id, Score.value).ext(distinct_on(Score.player_id))
```

**`func` is open-ended:** `func.anything(...)` produces the SQL function `anything(...)`. So `func.coalesce`, `func.date_trunc` and `func.row_number` all work, even though they aren't listed anywhere.

### Worked examples

**An aggregate with HAVING.** Each player's play count and best score, for players with more than 5 plays:

```python
best = func.max(Score.value).label("best")
statement = (
    select(Player.alias, func.count(Score.id).label("plays"), best)
    .join(Score)
    .group_by(Player.alias)
    .having(func.count(Score.id) > 5)
    .order_by(best.desc())          # order by the label object, not the string
)
```
```sql
SELECT player.alias, count(score.id) AS plays, max(score.value) AS best
FROM player JOIN score ON player.id = score.player_id
GROUP BY player.alias HAVING count(score.id) > 5 ORDER BY best DESC
```

**A subquery.** This is the leaderboard in [routes/leaderboard.py](../routes/leaderboard.py):

```python
best = (
    select(Score.player_id, Score.value.label("score"), Score.created_at)
    .ext(distinct_on(Score.player_id))
    .order_by(Score.player_id, Score.value.desc(), Score.created_at)
    .subquery()
)
statement = (
    select(best.c.player_id, Player.alias, best.c.score, best.c.created_at)
    .join(Player, Player.id == best.c.player_id)
    .order_by(best.c.score.desc(), best.c.created_at)
    .offset(offset).limit(limit)
)
```

After `.subquery()` you have a table-like object. Its columns are under `.c`, named by their labels (`best.c.score`, not `best.c.value`).

**A CTE.** Same idea, using `WITH`:

```python
best = (
    select(Score.player_id, func.max(Score.value).label("best"))
    .group_by(Score.player_id)
    .cte("best")
)
statement = (
    select(Player.alias, best.c.best)
    .join(best, best.c.player_id == Player.id)
    .order_by(best.c.best.desc())
)
```
```sql
WITH best AS (SELECT score.player_id AS player_id, max(score.value) AS best
              FROM score GROUP BY score.player_id)
SELECT player.alias, best.best FROM player JOIN best ON best.player_id = player.id
ORDER BY best.best DESC
```

**A window function.** Rank players by their best score, with ties sharing a rank:

```python
best = (
    select(Score.player_id, func.max(Score.value).label("best"))
    .group_by(Score.player_id)
    .subquery()
)
statement = select(
    best.c.player_id,
    best.c.best,
    func.rank().over(order_by=best.c.best.desc()).label("rank"),
)
# → [(35, 5000, 1), (33, 5000, 1), (41, 4969, 3), ...]
```

You'll want this pattern for a rank endpoint. Swap in `func.row_number()` for positions without ties.

### Subqueries in detail

#### A subquery holds no results

`.subquery()` (and `.cte()`, and `select()` itself) only **describes** SQL. Nothing runs until a statement is passed to `session.exec()`. If you pause in the debugger on a line like `best = (...).subquery()`, you'll find a large SQLAlchemy object with no rows in it, because there are none yet. Section 8 shows how to inspect it.

#### `.subquery()` vs `.scalar_subquery()`

SQL uses subqueries in two different ways, and SQLAlchemy has a separate method for each:

| You want | SQL | SQLAlchemy | Use it like |
|---|---|---|---|
| A **table** to select from or join | `FROM (SELECT ...) AS best` | `.subquery()` | `best.c.score`, `select(*best.c)`, `.join(best, ...)` |
| **One value** to compare or do arithmetic with | `WHERE pos = (SELECT pos FROM ...)` | `.scalar_subquery()` | `target_pos - 2`, `col == target_pos` |

Using the wrong one fails:

```python
target = select(ranked.c.pos).where(ranked.c.player_id == player_id).subquery()
target - 2
# TypeError: unsupported operand type(s) for -: 'Subquery' and 'int'
```

A scalar subquery has to return **exactly one row with one column**. If it returns several rows, Postgres raises `CardinalityViolation: more than one row returned by a subquery used as an expression`. Make sure its `WHERE` narrows it to one row, for example by primary key.

**Worked example: a player's rank and their neighbors.** This is `GET /players/{id}/rank`. It uses `best` from the leaderboard example above:

```python
ranked = (
    select(
        best.c.player_id,
        Player.alias,
        best.c.score,
        best.c.created_at,
        func.rank().over(order_by=best.c.score.desc()).label("rank"),
        func.row_number().over(
            order_by=[best.c.score.desc(), best.c.created_at, best.c.player_id]
        ).label("pos"),
    )
    .join(Player, Player.id == best.c.player_id)
    .subquery()                                         # a table: we select FROM it
)

target_pos = (
    select(ranked.c.pos)
    .where(ranked.c.player_id == player_id)
    .scalar_subquery()                                  # one value: we do arithmetic on it
)

statement = (
    select(*ranked.c)                                   # *ranked.c, see the next heading
    .where(ranked.c.pos.between(target_pos - 2, target_pos + 2))
    .order_by(ranked.c.pos)
)
```

Result for `seed-echo` (id 33) with the seed data. The tied pair share rank 1 but have different positions:

```
pos 1  seed-ghost  5000  rank 1
pos 2  seed-echo   5000  rank 1   ← target
pos 3  seed-mako   4969  rank 3
pos 4  seed-ion    4885  rank 4
```

Note `.where(ranked.c.player_id == player_id)` uses `==`. Writing `.where(ranked.c.player_id, player_id)` with a comma passes two separate conditions and fails with `ArgumentError: SQL expression for WHERE/HAVING role expected, got 5.`

#### `session.exec(select(subquery))` returns only the first column

This one is specific to SQLModel and fails without any error:

```python
session.exec(select(best)).all()       # → [5, 29, 30, ...]     first column only
session.exec(select(*best.c)).all()    # → [(5, 777, datetime(...)), ...]   full rows
session.execute(select(best)).all()    # → full rows too (plain SQLAlchemy, see below)
```

**Why:** SQLModel's `exec()` checks how many things you put in `select()`. With **one** thing, it assumes you want that thing itself rather than a one-item row, so it unwraps each row. That's what you want for `select(Score)`, which gives back `Score` objects instead of `(Score,)` tuples. But `select(best)` is also "one thing" (the subquery), so each row is unwrapped down to its first column, and the rest are dropped.

**Fix:** spread the columns with `select(*best.c)`, so `select()` receives several columns and `exec()` leaves the rows whole. In a route this matters because the next step, `dict(row._mapping)`, fails on a plain int with `AttributeError: 'int' object has no attribute '_mapping'`.

`session.execute()` (without the `x`) is SQLAlchemy's original method. It never unwraps, so `select(Score)` through it gives `(Score,)` tuples. Stick with `exec()` in routes and use `select(*sq.c)` for subqueries.

### One row per group: GROUP BY vs DISTINCT ON vs ROW_NUMBER

"One row per player" is a common need, and there are three ways to get it. They don't all return the same thing.

#### How they differ

- **GROUP BY** squashes each group into **one new row**. Every selected column that isn't in `GROUP BY` must go through an aggregate (`max`, `count`, `avg`, ...). Each aggregate is calculated **on its own**.
- **DISTINCT ON** keeps **one existing row** per group: the first one according to `ORDER BY`. All of that row's columns stay together.
- **ROW_NUMBER() OVER (PARTITION BY ...)** numbers the rows within each group. You keep the rows where the number is 1. The result is the same as DISTINCT ON, and it works in every database.

An example with one player's scores:

```
player_id | value | created_at
        5 |   777 | Dec 22
        5 |   682 | Dec 20
        5 |   777 | Dec 21
```

| Query | Result | Notes |
|---|---|---|
| `GROUP BY player_id` with `max(value), count(*)` | `5, 777, 3` | Correct: a summary of the group |
| `GROUP BY player_id` with `max(value), max(created_at)` | `5, 777, Dec 22` | **Mixed rows:** `Dec 22` is the latest date of any score, not the date of the 777 |
| `DISTINCT ON (player_id)` ... `ORDER BY player_id, value DESC, created_at` | `5, 777, Dec 21` | A real row: best score, earliest on a tie |
| `ROW_NUMBER()` partitioned by player, `rn = 1` | `5, 777, Dec 21` | Same as DISTINCT ON |

The "mixed rows" case is a quiet bug: the query runs and the values look reasonable. On this project's seed data, `max(created_at)` gave a date from a different row than the best score for **12 of 21 players**.

#### Which one to use

Ask yourself: **do I need other columns from the same row as the best value?**

| Need | Use |
|---|---|
| Only summaries per group (best score, count, average, total) | **GROUP BY** |
| The whole row that's "best" by some order (best score *and when it happened*) | **DISTINCT ON** (Postgres) or **ROW_NUMBER** (any database) |
| The top N rows per group (each player's best 3) | **ROW_NUMBER** with `rn <= 3` (DISTINCT ON only gives 1) |

The leaderboard needs `created_at` from the best score for its tie-break, so it uses DISTINCT ON.

#### The error that tells you GROUP BY is wrong

```python
select(Score.player_id, Score.value, Score.created_at).group_by(Score.player_id)
# GroupingError: column "score.value" must appear in the GROUP BY clause
#                or be used in an aggregate function
```

Postgres is saying: "this player has several values, so which one do you mean?" Wrapping `value` in `func.max()` satisfies the error, but if you also need `created_at`, switch to DISTINCT ON instead of wrapping that column too.

#### All three in SQLModel

```python
# GROUP BY: summaries only
summary = (
    select(
        Score.player_id,
        func.max(Score.value).label("best"),
        func.count().label("plays"),
    )
    .group_by(Score.player_id)
    .subquery()
)

# DISTINCT ON: one whole row per player (Postgres)
from sqlalchemy.dialects.postgresql import distinct_on
best = (
    select(Score.player_id, Score.value.label("score"), Score.created_at)
    .ext(distinct_on(Score.player_id))
    .order_by(Score.player_id, Score.value.desc(), Score.created_at)   # distinct column first
    .subquery()
)

# ROW_NUMBER: same rows as DISTINCT ON, works in any database
numbered = (
    select(
        Score.player_id,
        Score.value.label("score"),
        Score.created_at,
        func.row_number().over(
            partition_by=Score.player_id,                   # restart numbering per player
            order_by=[Score.value.desc(), Score.created_at],
        ).label("rn"),
    )
    .subquery()
)
best = (
    select(numbered.c.player_id, numbered.c.score, numbered.c.created_at)
    .where(numbered.c.rn == 1)                              # rn <= 3 for the top 3 per player
    .subquery()
)
```

The ROW_NUMBER version needs its own subquery because SQL doesn't allow a window function in `WHERE`. You number the rows in one query and filter them in an outer one.

For DISTINCT ON, the `ORDER BY` has to **start** with the distinct column (`player_id`). The columns after it decide which row comes first in each group, and that row is the one kept. To show the result in a different order (by score, for a leaderboard), sort again in an outer query, as the leaderboard does.

### Raw SQL is still allowed

```python
from sqlmodel import text
session.exec(text("SELECT count(*) FROM player")).one()      # → (26,)
session.exec(text("SELECT * FROM player WHERE id = :id"), params={"id": 5})
```

Always pass values as `:name` parameters, never with f-strings (that's how SQL injection happens). Raw SQL gives you rows, not objects, so section 5 applies.

---

## 5. Objects vs rows (the source of most 500s)

**What you put in `select()` decides what you get back:**

```python
session.exec(select(Score)).first()
# → Score(id=..., value=682, player_id=5, ...)    a full model object

session.exec(select(Score.player_id, Score.value)).first()
# → Row(5, 682)                                     a tuple-like Row
```

A `Row` works like a named tuple:

```python
row = session.exec(select(Score.player_id, Score.value)).first()
row.value          # 682      by name
row[0]             # 5        by position
row._mapping       # {'player_id': 5, 'value': 682}   as a dict
```

Why this matters in FastAPI: `response_model` validates what you return.

| You return | `response_model` | Result |
|---|---|---|
| `Score` objects | `ScorePublic` | ✓ FastAPI reads attributes from the object |
| `Row`s from a column select or `text()` | `ScorePublic` | ✗ 500: fields are missing |
| `[dict(r._mapping) for r in rows]` | A model whose fields **match the column labels** | ✓ |

The leaderboard 500 was the second case: the query returned `(player_id, score, achieved_at)` rows, but `ScorePublic` wanted `id, value, player, created_at`.

**Watch out for selecting a whole subquery:** `select(best)` looks like it should return rows, but `exec()` cuts each one down to its first column. Use `select(*best.c)`; see [Subqueries in detail](#subqueries-in-detail).

**Rule of thumb:** if you select a whole model, return objects with that model's `*Public` response model. If you select columns, write a response model whose field names match your `.label()`s, and return `dict(row._mapping)`.

**How to spot it:** the logs show `fastapi.exceptions.ResponseValidationError` listing missing fields, and the traceback contains no line of your code. The query worked and the failure happened after your function returned. `docker compose logs api` shows it.

---

## 6. Writing data

### Insert

```python
player = Player.model_validate(data)    # PlayerCreate → Player
session.add(player)
session.commit()                        # INSERT happens here
session.refresh(player)                 # reload from the db: now player.id is set
```

Until `commit()`, nothing is in the database and `player.id` is `None`. `refresh()` fetches values the database generated, such as the id.

### Update

```python
player = session.get(Player, player_id)
changes = data.model_dump(exclude_unset=True)   # only fields the client sent
player.sqlmodel_update(changes)
session.add(player)
session.commit()
session.refresh(player)
```

`exclude_unset=True` is what makes PATCH work. `PlayerUpdate(alias="x").model_dump(exclude_unset=True)` gives `{'alias': 'x'}`, so fields the client left out keep their current values.

You can also set attributes directly (`player.alias = "new"`) and commit. The session notices the change.

### Delete

```python
session.delete(player)      # one object
session.commit()

from sqlmodel import delete
session.exec(delete(Score).where(Score.player_id == 5))   # bulk: one DELETE statement
session.commit()
```

### Errors and rollback

When the database rejects a write, for example on a `UNIQUE` violation, SQLAlchemy raises `IntegrityError` and the session's transaction is left broken. **Call `session.rollback()` before using the session again:**

```python
try:
    session.commit()
except IntegrityError:
    session.rollback()
    raise HTTPException(409, "Player with alias already exists.")
```

Relying on the database constraint and catching the error, as `create_player` does, is safer than checking first ("does this alias exist?") and inserting second. Two requests can both pass the check before either inserts.

---

## 7. Relationships

```python
# model/player.py
scores: list["Score"] = Relationship(back_populates="player")
# model/score.py
player: Player = Relationship(back_populates="scores")
```

`Relationship` isn't a column. The column is `player_id`. A relationship is a Python attribute that loads related rows for you:

```python
player = session.get(Player, 5)
player.scores              # runs SELECT * FROM score WHERE player_id = 5 now
player.scores[0].player    # back to the Player (already loaded, no new query)
```

`back_populates` connects the two sides, so changing one updates the other in memory.

### Lazy loading and the N+1 problem

By default, related rows load the first time you access them ("lazy" loading). That's fine for one player. In a loop it's a query per item:

```python
players = session.exec(select(Player)).all()      # 1 query
for p in players:
    print(len(p.scores))                          # +1 query for EACH player
```

This is the N+1 problem. To load everything up front, use `selectinload`:

```python
from sqlalchemy.orm import selectinload
players = session.exec(select(Player).options(selectinload(Player.scores))).all()   # 2 queries total
```

The same thing happens when a `ScorePublic` response includes `player`: FastAPI reads `score.player` for each score, and each read is a query. For a 10-row page that doesn't matter. For large lists, use `selectinload(Score.player)`.

### Assigning relationships

You can set the object instead of the id:

```python
session.add(Score(player=player, value=100))   # player_id filled in at commit
```

This is useful when `player` is new and doesn't have an id yet. `seed.py` uses it.

---

## 8. Trying queries before writing code

### A. Plain SQL in `psql`

```
docker compose exec db psql -U app -d leaderboard
```
```
\dt                 list tables
\d score            columns, indexes, foreign keys
EXPLAIN ANALYZE SELECT ...;
\q
```

Use this to get the SQL right first.

### B. SQLModel in a Python shell (with the app's own engine)

```
docker compose exec api python
```
```python
from sqlmodel import Session, select, func, col, text
from db import engine
from model.player import Player
from model.score import Score
s = Session(engine)

stmt = select(Player.alias, func.count(Score.id)).join(Score).group_by(Player.alias)
s.exec(stmt).all()
```

### C. Print the SQL a statement produces

This is the best way to check your SQLModel against the SQL you meant to write:

```python
print(stmt.compile(engine, compile_kwargs={"literal_binds": True}))
```

Passing `engine` makes it print Postgres syntax (such as `DISTINCT ON`). `literal_binds` puts real values in place of `%(param)s` placeholders.

To print **every** query the app runs, set `create_engine(db_url, echo=True)` in `db.py` for a while.

### D. The debugger

With the debug stack running (`docker compose -f compose.yaml -f compose.debug.yaml up --build --watch`, then attach "Attach to API (Docker)" in VS Code), pause at a breakpoint in a route and run queries in the Debug Console with that request's `session`.

**Inspecting a subquery or statement.** Hovering over one shows a large SQLAlchemy object with no rows (see [Subqueries in detail](#subqueries-in-detail)). Step past the line that builds it, then type these in the Debug Console:

```python
# The SQL it produces (a subquery needs wrapping in select() first)
print(select(best).compile(session.bind, compile_kwargs={"literal_binds": True}))

# Its column names
best.c.keys()                              # ['player_id', 'score', 'created_at']

# Its rows: note the *best.c
session.exec(select(*best.c).limit(10)).all()

# For a full statement, the same calls without the wrapping:
print(statement.compile(session.bind, compile_kwargs={"literal_binds": True}))
session.exec(statement).all()
```

`session.bind` is the engine, so this works anywhere you have a session.

**When your edit doesn't seem to take effect:** if what you print or step through doesn't match the file you edited, the container is running old code. The Dockerfile copies your code into the image at build time, so edits only reach the container through `--watch`, which runs only while that `up --watch` command is running in the foreground. (`up -d` has no watch.) Check with:

```
docker compose exec api sed -n '60,90p' /app/routes/player.py    # what the container has
```

To fix it, restart the stack with `--watch` and leave that terminal open (you'll see a `Syncing` line on each save), or rebuild once with `up --build -d`. Reattach the debugger after the container restarts.

To check each layer of a query, inspect them in order: `best`, then `ranked`, then `statement`. The first one that returns unexpected rows is where the problem is.

**A workflow that works well:** write the SQL in psql → translate it to SQLModel in the Python shell → compare the printed SQL with yours → move it into the route.

---

## 9. Seeding the database

### Choosing an approach

| Approach | Good for | Downside |
|---|---|---|
| **Python script using your models** ([seed.py](../seed.py)) | Ongoing dev data | None worth noting; this is the default |
| SQL file through `psql` | One-off loads, very large data (`COPY`) | Breaks without warning when models change |
| Requests in `app.http` | Testing the API itself | Too slow for 100+ rows |
| Alembic data migration | Reference data production needs (e.g. a country list) | Too heavy for test data |

A script that uses your models goes through the same engine and table definitions as the app, so a renamed column fails loudly in the script instead of producing wrong data.

### Running it

```
docker compose exec api python seed.py            # add seed data (skips what exists)
docker compose exec api python seed.py --reset    # delete seed data, then seed again
```

If the container doesn't have the file yet (`can't open file '/app/seed.py'`), the stack isn't running with `--watch`, so new files aren't synced. Either restart it with `--watch` or pipe the file in:

```
docker compose exec -T api python - < seed.py
```

### What makes a good seed script

**1. It's safe to run again.** Running it twice shouldn't double the data. `seed.py` loads the seed aliases that already exist and skips them:

```python
existing = set(session.exec(
    select(Player.alias).where(col(Player.alias).startswith(PREFIX))
).all())
...
if alias in existing:
    continue
```

**2. Seed data is labeled.** Every seed player is named `seed-…`, so `--reset` can delete exactly that data and leave alone the players you created through `app.http`:

```python
seed_ids = select(Player.id).where(col(Player.alias).startswith(PREFIX))
session.exec(delete(Score).where(col(Score.player_id).in_(seed_ids)))   # children first
session.exec(delete(Player).where(col(Player.alias).startswith(PREFIX)))
```

Scores are deleted before players because `score.player_id` references `player.id`. The other order fails with a foreign key error. Note that `seed_ids` is a `select()` passed into `.in_()`, which becomes `WHERE player_id IN (SELECT ...)`.

**3. It's reproducible.** `random.seed(42)` makes the "random" data the same on every run. After a `--reset`, the leaderboard looks the same, so you can compare results before and after a code change.

**4. It covers edge cases on purpose.** Random data rarely hits the cases your code has to handle, so `seed.py` adds a two-way tie at the top score to test ranking ties. Ideas for more:
- A player with no scores (should they appear on the leaderboard?)
- Scores at exactly `0` and `5000` (the limits)
- Two scores with the same value from one player (which `created_at` wins?)

**5. It uses the session the way the app does:** add everything, then `commit()` once. A single commit is one transaction, so a failure partway through leaves nothing half-inserted. It's also much faster than committing row by row.

**6. It remembers that table models don't validate.** `Score(value=99999)` would be inserted without complaint (see section 2). Keep generated values inside the rules yourself, as `SCORE_RANGE` does. Otherwise validate through the create model first: `Score.model_validate(ScoreCreate(...))`.

### Starting completely fresh

```
docker compose down -v                 # -v deletes the dbdata volume: ALL data is gone
docker compose up --watch -d
docker compose exec api python seed.py
```

---

## 10. Common errors

| Symptom | Cause | Fix |
|---|---|---|
| 500 with `ResponseValidationError: Field required` | Returned rows or dicts don't match `response_model` | Section 5: match the labels to a response model |
| `IntegrityError` ... `duplicate key` | A `UNIQUE` constraint was violated | Catch it, `rollback()`, return 409 |
| `PendingRollbackError` or `InFailedSqlTransaction` | You used the session after a failed statement or commit without rolling back | Call `session.rollback()` in the `except` |
| `player.id` is `None` after `add()` | Nothing is inserted until commit | `commit()` then `refresh()` |
| `RuntimeError: Not a SQLAlchemy column` | Passed a string or label name to `col()` | Use the label object: `best = func.max(...).label("best")`, then `best.desc()` |
| `SELECT DISTINCT ON expressions must match initial ORDER BY` | `distinct_on(col)` without `order_by(col, ...)` first | Order by the distinct column first, then re-sort in an outer query |
| A list of ints (e.g. `[5, 29, 30]`) instead of rows, or `'int' object has no attribute '_mapping'` | `session.exec(select(subquery))` unwraps to the first column | `select(*subquery.c)` |
| `TypeError: unsupported operand type(s) for -: 'Subquery' and 'int'` | Did arithmetic on a `.subquery()` | `.scalar_subquery()` |
| `CardinalityViolation: more than one row returned by a subquery used as an expression` | A scalar subquery matched several rows | Narrow its `WHERE` to exactly one row |
| `ArgumentError: SQL expression for WHERE/HAVING role expected, got 5` | `.where(col, value)` with a comma | `.where(col == value)` |
| `AttributeError` on `sq.c.some_name` | The column is named by its `.label()`, not its original name | Check `sq.c.keys()` |
| `GroupingError: column "score.value" must appear in the GROUP BY clause` | Selected a column that isn't grouped or aggregated | Aggregate it, or use DISTINCT ON if you need the whole row ([One row per group](#one-row-per-group-group-by-vs-distinct-on-vs-row_number)) |
| A grouped query returns dates or values that don't belong with the best score | Each `max()` in a GROUP BY is calculated separately | DISTINCT ON or ROW_NUMBER |
| Printed SQL or debugger behavior doesn't match your edits | The container is running old code (no `--watch`) | Restart with `up --watch` (section 8D) |
| The page is slow and the logs show many identical queries | N+1 lazy loading | `selectinload(...)` (section 7) |
| `SADeprecationWarning: Passing expression to distinct` | Old `DISTINCT ON` syntax | `.ext(distinct_on(col))` |
| Invalid values in the db despite `ge=`/`le=` | Table models skip validation | Validate through a `*Create` model first |

---

## 11. Practice

Do each one in the Python shell first, check the printed SQL, then build the endpoint.

1. **Player stats:** for one player, return `plays`, `best`, `average` and `last_played`. (`func.count`, `func.max`, `func.avg`, `func.max(created_at)`)
2. **Leaderboard with rank:** add a `rank` field to `LeaderboardEntry` using `func.rank().over(...)`. Check that the two tied seed players both get rank 1 and the next player gets rank 3.
3. **Player's rank and neighbors:** `GET /players/{id}/rank` returns that player plus 2 above and 2 below. Translate the commented-out CTE in `routes/leaderboard.py` into a `.cte()` with `func.row_number()`.
4. **Recent scores:** scores from the last 24 hours (`.where(Score.created_at > datetime.now(UTC) - timedelta(days=1))`).
5. **Fix an N+1:** turn on `echo=True`, call `GET /scores?limit=20`, count the queries, then add `selectinload(Score.player)` and count again.
6. **Extend the seed:** add a player with no scores and decide (in [DECISIONS.md](DECISIONS.md)) whether they appear on the leaderboard.
