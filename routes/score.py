from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from db import get_session
from model.player import Player
from model.score import Score, ScorePublic, ScoreCreate, ScoreUpdate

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

@router.post("", response_model=ScorePublic)
def create_score(score: ScoreCreate, session: Session = Depends(get_session)) -> Score:
    if score.player is not None:
        player = session.get(Player, score.player_id)
        if not player:
            raise HTTPException(status_code=404, detail="Player not found")
    else:
        player = Player.model_validate(score.player)
        
    # db_score = Score.model_validate(score)
    db_score = Score(value=score.value, player=player)
    session.add(db_score)
    session.commit()
    session.refresh(db_score)
    return db_score

@router.patch("/{score_id}", response_model=ScorePublic)
def update_score(score_id: int, score: ScoreUpdate, session: Session = Depends(get_session)) -> Score:
    score_db = session.get(Score, score_id)
    if not score_db:
        raise HTTPException(status_code=404, detail="Score not found")
    score_data = score.model_dump(exclude_unset=True)
    score_db.sqlmodel_update(score_data)
    session.add(score_db)
    session.commit()
    session.refresh(score_db)
    return score_db

@router.delete("/{score_id}")
def delete_score(score_id: int, session: Session = Depends(get_session)):
    score = session.get(Score, score_id)
    if not score:
        raise HTTPException(status_code=404, detail="Score not found")
    session.delete(score)
    session.commit()
    return {"ok": True}
