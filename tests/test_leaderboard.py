"""GET /leaderboard: best score per player (D1), ties (D2) and paging."""


def aliases(rows: list[dict]) -> list[str]:
    return [row["alias"] for row in rows]


def test_uses_each_players_best_score(client, create_player, add_score):
    alice = create_player("alice")
    add_score(alice["id"], 300)
    add_score(alice["id"], 100, minutes=1)  # a later, lower score changes nothing

    rows = client.get("/leaderboard").json()

    assert len(rows) == 1                  # one row per player, not per score
    assert rows[0]["score"] == 300


def test_players_without_scores_are_not_listed(client, create_player, add_score):
    alice = create_player("alice")
    create_player("bob")
    add_score(alice["id"], 100)

    assert aliases(client.get("/leaderboard").json()) == ["alice"]


def test_ties_share_a_rank_and_the_next_rank_skips(client, create_player, add_score):
    alice, bob, carol = create_player("alice"), create_player("bob"), create_player("carol")
    add_score(alice["id"], 500)
    add_score(bob["id"], 500, minutes=1)
    add_score(carol["id"], 400)

    rows = client.get("/leaderboard").json()

    # D2: RANK() gives 1, 1, 3 (not DENSE_RANK's 1, 1, 2)
    assert [row["rank"] for row in rows] == [1, 1, 3]


def test_tie_goes_to_whoever_scored_first(client, create_player, add_score):
    alice, bob = create_player("alice"), create_player("bob")
    add_score(alice["id"], 500, minutes=10)
    add_score(bob["id"], 500, minutes=0)    # bob reached 500 first

    assert aliases(client.get("/leaderboard").json()) == ["bob", "alice"]


def test_exact_tie_falls_back_to_player_id(client, create_player, add_score):
    alice, bob = create_player("alice"), create_player("bob")
    add_score(bob["id"], 500)               # same score, same moment
    add_score(alice["id"], 500)

    assert aliases(client.get("/leaderboard").json()) == ["alice", "bob"]  # lower id first


def test_pages_have_no_gaps_or_duplicates(client, create_player, add_score):
    # Lots of ties, so a missing tie-break would show up as shuffled pages.
    for i in range(7):
        player = create_player(f"p{i}")
        add_score(player["id"], 100 if i < 4 else 50)

    everyone = client.get("/leaderboard?limit=100").json()
    pages = [
        client.get(f"/leaderboard?limit=3&offset={offset}").json()
        for offset in (0, 3, 6)
    ]

    assert [row for page in pages for row in page] == everyone
    assert len(everyone) == 7


def test_bad_paging_values_are_422(client):
    for query in ("limit=0", "limit=101", "offset=-1", "limit=abc"):
        response = client.get(f"/leaderboard?{query}")
        assert response.status_code == 422, query
