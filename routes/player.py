from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, col, func, select, text
from db import get_session
from model.player import Player, PlayerPublic, PlayerCreate, PlayerRanks
from model.score import Score
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import distinct_on

router = APIRouter(prefix="/players", tags=["player"])

@router.get("", response_model=list[PlayerPublic])
def read_players(
    session: Session = Depends(get_session),
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0)
) -> list[PlayerPublic]:
    players = session.exec(
        select(Player)
        .offset(offset)
        .limit(limit)
    ).all()
    return players

@router.get("/{player_id}", response_model=PlayerPublic)
def read_player(
    player_id: int,
    session: Session = Depends(get_session)
) -> PlayerPublic:
    player = session.get(Player, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")
    return player

@router.post("", response_model=PlayerPublic, status_code=201)
def create_player(data: PlayerCreate, session: Session = Depends(get_session)) -> Player:
    player = Player.model_validate(data)
    
    session.add(player)
    try:
        session.commit()
        session.refresh(player)
        return player
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Player with alias already exists.",
        )

@router.get("/{player_id}/rank", response_model=PlayerRanks)
def get_player_rank(
    player_id: int,
    session : Session = Depends(get_session)
) -> PlayerRanks:
    player = session.get(Player, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")

    # statement = text("""
    #     WITH best AS (
    #         SELECT DISTINCT ON (player_id) player_id, value, created_at
    #         FROM score
    #         ORDER BY player_id, value DESC, created_at ASC
    #     ),
    #     ranked AS (
    #         SELECT b.*, p.alias,
    #             RANK()       OVER (ORDER BY value DESC) AS rank,
    #             ROW_NUMBER() OVER (ORDER BY value DESC, created_at, player_id) AS pos
    #         FROM best b JOIN player p ON p.id = b.player_id
    #     )
    #     SELECT * FROM ranked
    #     WHERE pos BETWEEN (SELECT pos FROM ranked WHERE player_id = :player_id) - 2
    #                 AND (SELECT pos FROM ranked WHERE player_id = :player_id) + 2
    #     ORDER BY pos;
    #     """, params={"player_id": player_id}
    # )

    # SELECT DISTINCT ON (player_id), value AS score, created_at
    # FROM Score
    # ORDER BY player_id, value DESC, created_at
    best = (
        select(
            Score.player_id,
            Score.value.label("score"),
            Score.created_at)
        .ext(distinct_on(Score.player_id))
        .order_by(
            Score.player_id,
            Score.value.desc(),
            Score.created_at
        )
        .subquery()
    )

    # SELECT
    #   best.player_id, best.score, best.created_at,
    #   Player.alias,
    #   RANK()       OVER (ORDER BY score DESC) AS rank
    #   ROW_NUMBER() OVER (ORDER BY score DESC, created_at, player_id) AS pos  
    # FROM best
    # JOIN Player ON Player.id = best.player_id
    ranked = (
        select(
            best.c.player_id,
            Player.alias,
            best.c.score,
            best.c.created_at,
            func.rank().over(order_by=col(best.c.score).desc()).label("rank"),
            func.row_number().over(
                order_by=[
                    best.c.score.desc(),
                    best.c.created_at,
                    best.c.player_id
                ]
            ).label("pos")
        )
        .join(Player, Player.id == best.c.player_id)
        .subquery()
    )

    # SELECT ranked.pos
    # FROM ranked
    # WHERE ranked.player_id = {player_id}
    ranked_pos = (
        select(ranked.c.pos)
        .where(ranked.c.player_id == player_id)
        .scalar_subquery()
    )


    # 1) Get player's rank..
    player_rank = session.exec(select(*ranked.c).where(ranked.c.player_id == player_id)).first()
    if player_rank is None:
        raise HTTPException(status_code=404, detail="Player has no scores")

    # 2) Get player's ranked below..
    players_below = session.exec(
        select(*ranked.c)
        .where(ranked.c.pos < ranked_pos)
        .order_by(ranked.c.pos.desc())
        .limit(2)
    ).all()

    # 3) Get player's ranked above..
    players_above = session.exec(
        select(*ranked.c)
        .where(ranked.c.pos > ranked_pos)
        .order_by(ranked.c.pos.asc())
        .limit(2)
    ).all()


    # SELECT *
    # FROM ranked
    # WHERE pos BETWEEN (ranked_pos - 2, ranked_pos + 2)
    # ORDER BY pos;
    
    # statement = (
    #     select(*ranked.c)
    #     .where(ranked.c.pos.between(ranked_pos - 2, ranked_pos + 2))
    #     .order_by(ranked.c.pos)
    # )
    # rows = [dict(row._mapping) for row in session.exec(statement).all()]
    
    return {
        "player": player_rank,
        "below": players_below,
        "above": players_above,
    }