from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from db import get_session
from model.player import Player
from model.score import Score, ScorePublic, ScoreCreate

router = APIRouter(prefix="/score", tags=["score"])

@router.get("", response_model=list[ScorePublic])
def read_scores(session: Session = Depends(get_session), limit: int = 100, offset: int = 0) -> list[Score]:
    scores = session.exec(select(Score).offset(offset).limit(limit)).all()
    return scores

@router.get("/{score_id}", response_model=ScorePublic)
def read_score(score_id: int, session: Session = Depends(get_session)) -> Score:
    score = session.get(Score, score_id)
    if not score:
        raise HTTPException(status_code=404, detail="Score not found")
    return score

@router.post("", response_model=ScorePublic, status_code=201)
def create_score(score: ScoreCreate, session: Session = Depends(get_session)) -> Score:
    # player = session.get(Player, score.player_id)
    # if not player:
    #     raise HTTPException(status_code=404, detail="Player not found")
    # db_score = Score(value=score.value, player=player)

    db_score = Score.model_validate(score)
    session.add(db_score)
    session.commit()
    session.refresh(db_score)
    return db_score