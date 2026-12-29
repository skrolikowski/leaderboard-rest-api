"""POST /scores: validation and idempotency (D5)."""
import pytest
from sqlmodel import func, select

import routes.score as score_routes
from model.score import Score


def count_scores(db) -> int:
    return db.exec(select(func.count()).select_from(Score)).one()


# ── Validation: every bad input is a 4xx, never a 500 ───────────────────────
@pytest.mark.parametrize(
    "body, status",
    [
        ({"player_id": 999, "value": 10}, 404),   # player doesn't exist
        ({"player_id": 1, "value": -1}, 422),     # below the minimum
        ({"player_id": 1, "value": 5001}, 422),   # above the maximum
        ({"player_id": 1}, 422),                  # value missing
        ({"player_id": 1, "value": "ten"}, 422),  # wrong type
    ],
)
def test_invalid_score_is_rejected(client, create_player, body, status):
    create_player("alice")  # id 1
    response = client.post("/scores", json=body)
    assert response.status_code == status, response.text


def test_idempotency_key_too_long(client, create_player):
    alice = create_player("alice")
    response = client.post(
        "/scores",
        json={"player_id": alice["id"], "value": 10},
        headers={"Idempotency-Key": "k" * 256},
    )
    assert response.status_code == 422


# ── Idempotency ─────────────────────────────────────────────────────────────
def test_score_without_key_is_created(client, create_player, db):
    alice = create_player("alice")
    response = client.post("/scores", json={"player_id": alice["id"], "value": 100})
    assert response.status_code == 201
    assert response.json()["value"] == 100
    assert count_scores(db) == 1


def test_retry_with_same_key_stores_once(client, create_player, db):
    alice = create_player("alice")
    body = {"player_id": alice["id"], "value": 100}
    headers = {"Idempotency-Key": "abc-123"}

    first = client.post("/scores", json=body, headers=headers)
    retry = client.post("/scores", json=body, headers=headers)

    assert first.status_code == 201
    assert retry.status_code == 200                    # D5: replay returns 200
    assert retry.json()["id"] == first.json()["id"]    # the original score
    assert count_scores(db) == 1


def test_same_key_different_body_is_409(client, create_player, db):
    alice = create_player("alice")
    headers = {"Idempotency-Key": "abc-123"}
    client.post("/scores", json={"player_id": alice["id"], "value": 100}, headers=headers)

    response = client.post("/scores", json={"player_id": alice["id"], "value": 999}, headers=headers)

    assert response.status_code == 409
    assert count_scores(db) == 1


def test_race_on_same_key_replays_instead_of_409(client, create_player, db, monkeypatch):
    """Two requests with the same key arrive together: both pass the "does this
    key exist?" check, one inserts, and the other hits the unique constraint.
    The loser should replay the stored score, not fail.

    Real concurrency is hard to trigger reliably, so we fake the race: the
    first `_replay` call (the up-front check) pretends the key isn't there yet.
    """
    alice = create_player("alice")
    body = {"player_id": alice["id"], "value": 100}
    headers = {"Idempotency-Key": "abc-123"}
    first = client.post("/scores", json=body, headers=headers)

    real_replay = score_routes._replay
    calls = {"n": 0}

    def replay_that_misses_once(*args):
        calls["n"] += 1
        if calls["n"] == 1:
            return None  # the up-front check "loses the race"
        return real_replay(*args)

    monkeypatch.setattr(score_routes, "_replay", replay_that_misses_once)

    retry = client.post("/scores", json=body, headers=headers)

    assert calls["n"] == 2, "the IntegrityError path should have replayed"
    assert retry.status_code == 200, retry.text
    assert retry.json()["id"] == first.json()["id"]
    assert count_scores(db) == 1
