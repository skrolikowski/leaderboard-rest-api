# Decisions Doc
AI drafts code. You make D1–D6 and own the numbers and the review.
Before each commit, read the diff and write one line on why it's correct. If you can't explain a line, don't commit it. Ask for an explanation or rewrite it.
Commit at each checkpoint above. Small commits are easier to justify

## D1. What is a player's "rank"?
The ticket says "a player's rank and neighbors", and that only makes sense with one row per player. The usual choice is the player's best score. The alternative is that every score is its own leaderboard entry, the arcade style where a player can hold several spots. Pick one. Best-per-player is the common answer and what the rest of this plan assumes.

### Decision
Players will be ranked by their top score, grouped by `player_id`, `value`, and `created_at` for duplicates, showing only the most recent, top score per player.

1) First we get a list of player's top score sorted by the most recent (`best`).
```sql
SELECT DISTINCT ON (player_id), value AS score, created_at
FROM Score
ORDER BY player_id, value DESC, created_at
```

2) Next we get a ranked list of players ordered by their scoring position (`ranked`).
```sql
SELECT
    best.player_id, best.score, best.created_at,
    Player.alias,
    RANK()       OVER (ORDER BY score DESC) AS rank
    ROW_NUMBER() OVER (ORDER BY score DESC, created_at, player_id) AS pos  
FROM best
JOIN Player ON Player.id = best.player_id
```

3) We can ask for a specific player's rank from the `ranked` subquery (`player_rank`):
```sql
SELECT *
FROM ranked
WHERE player_id = {player_id}
```

4) We can also ask for the player's below and above (respectively) the current player:
```sql
SELECT *
FROM ranked
WHERE ranked.player_id < {player_rank.pos}
ORDER BY ranked.pos DESC
LIMIT 2

SELECT *
FROM ranked
WHERE ranked.player_id > {player_rank.pos}
ORDER BY ranked.pos ASC
LIMIT 2
```

### Alternative Considerations
- Saving one player record with top score; any added score for player that isn't larger than existing score is overridden; save updated at date-time. Con: can't see history of scores
- Base rank on average of all scores recorded; this changes what is means to be a "good ranking player" and considers consistency; if they have really bad scores and really good scores it shows they are overall average instead of only focusing on the top scores.

## D2. How do ties work?
There are two separate questions:
1) What rank number is shown? RANK() gives 1, 2, 2, 4 (standard competition ranking). DENSE_RANK() gives 1, 2, 2, 3. ROW_NUMBER() never ties.
2) What order are tied players listed in? It must be deterministic, or paging and neighbors will jitter between requests. A common tiebreak: whoever reached the score first ranks higher, then player_id as a final tiebreak.

A typical answer is to show RANK() and order by best DESC, achieved_at ASC, player_id ASC. Whatever you pick, you test it in Step 5.

RANK() for display, order by best DESC, achieved_at ASC, player_id ASC.

- **Alternatives considered:**
- Did one of the two tied players have the same high score multiple times?
- Who entered the high score first
- Sort by display name (alias). Con: people with alias's higher on the alphabet will always be lower on the rank list

## D3. Where does ranking happen?
In v1, compute it at query time with SQL window functions over the score table. Don't add a cache table. This is deliberately the simple baseline, and v2 (Redis sorted sets) gets measured against it. That makes for a good interview story.

### Decision
Rank happens during API calles to /leaderboard and players/{id}/rank requests. No caching table as of now.

## D4. What is the scope of POST /scores?
Right now it can also create a player inline (player: {alias}). That combines two writes and two failure modes (duplicate alias, idempotency) in one endpoint. I recommend splitting it: POST /players creates a player, and POST /scores takes player_id only. Also decide whether PATCH and DELETE on scores should exist at all. Editing a submitted score is odd for a leaderboard, and the ticket doesn't ask for it. Deleting code is a valid decision. Write down why.

### Decision
Assume player_id already exists when the score is entered.

POST /scores with non-existant {player_id} will throw a 404: Player not found. Player's are assumed to exist before recording score values for them.

Since player records are considered to be external to the leaderboard we are leaving out the ability to PATCH/DELETE player records.

> (Optional:) Write one ADR line saying that in production player_id would come from the auth token and the players table would be a copy of data owned by an account service.

## D5. Idempotency design
The requirement is that the client sends Idempotency-Key: <uuid>, and a retry with the same key stores nothing new and returns the original result.

### Decision
- pass unique `idempotency_key` in header per request
- `idempotency_key` is optional, leaving duplicate records to be created
- in rare case `idempotency_key` is the same for two different requests (diff players), return 409 anyway

### SubDecisions
[DA] Leave `idempotency_key` as optional
[DB] Unique constraint for `idempotency_key` over combined `(player_id, idempotency_key)` - allowing for same key between players; really not necessary as conflicts between duplicate keys would be rare. Pros: less 409 conflict errors, e.g. if duplicate key created for new player and would return 409 over 201
[DC] Dedicated `idempotency_keys` table? - this is a simple project and this is unnecessary

## D6. URL shape.
The ticket uses /leaderboard and /players/{id}/rank. Use plural resource names throughout: /players, /scores.

### Decision
Decided to use plurl route names over singular as it's more of a standard.