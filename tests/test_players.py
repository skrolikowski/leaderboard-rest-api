"""Players: creation, validation, and GET /players/{id}/rank."""
import pytest


# ── Creation and validation ─────────────────────────────────────────────────
def test_create_player(client):
    response = client.post("/players", json={"alias": "alice"})
    assert response.status_code == 201
    assert response.json() == {"id": 1, "alias": "alice"}


def test_duplicate_alias_is_409(client, create_player):
    create_player("alice")
    response = client.post("/players", json={"alias": "alice"})
    assert response.status_code == 409


@pytest.mark.parametrize(
    "alias",
    [
        "",             # empty
        "   ",          # only whitespace
        "two words",    # contains a space
        "x" * 257,      # too long
    ],
)
def test_invalid_alias_is_422(client, alias):
    response = client.post("/players", json={"alias": alias})
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("query", ["limit=-1", "limit=0", "limit=101", "offset=-1"])
def test_bad_paging_values_are_422(client, query):
    response = client.get(f"/players?{query}")
    assert response.status_code == 422, query


# ── Rank and neighbors ──────────────────────────────────────────────────────
@pytest.fixture
def five_players(create_player, add_score):
    """p1 (500) > p2 (400) > p3 (300) > p4 (200) > p5 (100). Returns their ids."""
    ids = {}
    for n, value in enumerate([500, 400, 300, 200, 100], start=1):
        player = create_player(f"p{n}")
        add_score(player["id"], value)
        ids[f"p{n}"] = player["id"]
    return ids


def rank_of(client, player_id) -> dict:
    response = client.get(f"/players/{player_id}/rank")
    assert response.status_code == 200, response.text
    return response.json()


def aliases(rows: list[dict]) -> list[str]:
    return [row["alias"] for row in rows]


def test_middle_player_has_two_neighbors_each_side(client, five_players):
    body = rank_of(client, five_players["p3"])

    assert body["player"]["alias"] == "p3"
    assert body["player"]["rank"] == 3
    # "above" = better-ranked players, listed in leaderboard order (best first),
    # so a client can render above + [player] + below top to bottom.
    assert aliases(body["above"]) == ["p1", "p2"]
    assert aliases(body["below"]) == ["p4", "p5"]


def test_top_player_has_nobody_above(client, five_players):
    body = rank_of(client, five_players["p1"])
    assert body["above"] == []
    assert aliases(body["below"]) == ["p2", "p3"]


def test_last_player_has_nobody_below(client, five_players):
    body = rank_of(client, five_players["p5"])
    assert aliases(body["above"]) == ["p3", "p4"]
    assert body["below"] == []


def test_rank_matches_the_leaderboard(client, five_players):
    """Both endpoints rank the same way, so they must agree."""
    board = {row["player_id"]: row["rank"] for row in client.get("/leaderboard").json()}
    for player_id in five_players.values():
        assert rank_of(client, player_id)["player"]["rank"] == board[player_id]


def test_rank_of_unknown_player_is_404(client):
    response = client.get("/players/999/rank")
    assert response.status_code == 404
    assert response.json()["detail"] == "Player not found"


def test_rank_of_player_without_scores_is_404(client, create_player):
    alice = create_player("alice")
    response = client.get(f"/players/{alice['id']}/rank")
    assert response.status_code == 404
    assert response.json()["detail"] == "Player has no scores"
