from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select, func
from db import get_session
from model.player import Player
from model.score import Score, ScorePublic, ScoreCreate

router = APIRouter(tags=["score"])

@router.get("/scores", response_model=list[ScorePublic])
def read_scores(session: Session = Depends(get_session), limit: int = 100, offset: int = 0) -> list[Score]:
    scores = session.exec(select(Score).offset(offset).limit(limit)).all()
    return scores

@router.get("/scores/{score_id}", response_model=ScorePublic)
def read_score(score_id: int, session: Session = Depends(get_session)) -> Score:
    score = session.get(Score, score_id)
    if not score:
        raise HTTPException(status_code=404, detail="Score not found")
    return score

@router.post("/scores", response_model=ScorePublic, status_code=201)
def create_score(score: ScoreCreate, session: Session = Depends(get_session)) -> Score:

    # Dev-note: "database check vs validation"
    # - ScoreCreate will handle validation for expected data tyeps
    # - Check the existence of player_id within the db and return 404: player not found

    player = session.get(Player, score.player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")

    db_score = Score(value=score.value, player_id=player.id)

    session.add(db_score)
    session.commit()
    session.refresh(db_score)
    return db_score

@router.get("/players/{player_id}/scores", response_model=list[ScorePublic])
def get_player_scores(player_id: int, session: Session = Depends(get_session)) -> list[ScorePublic]:
    player = session.get(Player, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")
    return player.scores

@router.get("/players/{player_id}/scores/rank", response_model=ScorePublic)
def get_player_max_score(player_id: int, session: Session = Depends(get_session)) -> ScorePublic:
    statement = (
        select(Score)
        .where(Score.player_id == player_id)
        .order_by(Score.value.desc(), Score.created_at.asc())
        .limit(1)
    )
    max_score = session.exec(statement).first()
    if max_score is None:
        raise HTTPException(status_code=404, detail="No scores for this player")
    return max_score