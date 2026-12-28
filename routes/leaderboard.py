from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, col, func, select
from db import get_session
from model.player import Player, PlayerRank
from model.score import Score
from sqlalchemy.dialects.postgresql import distinct_on

router = APIRouter(prefix="/leaderboard", tags=["leaderboard"])

@router.get("", response_model=list[PlayerRank])
def read_leaderboard(
    session: Session = Depends(get_session),
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0)
) -> list[PlayerRank]:
    
    best = (
        select(Score.player_id,
               Score.value.label("score"),
               Score.created_at)
        .ext(distinct_on(Score.player_id))
        .order_by(Score.player_id,
                  Score.value.desc(),
                  Score.created_at)
        .subquery()
    )

    statement = (
        select(
            func.rank().over(order_by=col(best.c.score).desc()).label("rank"),
            best.c.player_id,
            Player.alias,
            best.c.score,
            best.c.created_at)
        .join(Player, Player.id == best.c.player_id)
        .order_by(best.c.score.desc(), best.c.created_at, best.c.player_id)
        .offset(offset)
        .limit(limit)
    )

    # Dev-note:
    # row._mapping turns each row into a dict keyed by column name
    return [dict(row._mapping) for row in session.exec(statement).all()]

    