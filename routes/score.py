from fastapi import APIRouter, Header, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlmodel import Session, select
from db import get_session
from model.player import Player
from model.score import Score, ScorePublic, ScoreCreate
from sqlalchemy.exc import IntegrityError

router = APIRouter(tags=["score"])

def _replay(session, key, data, response):
    if key is None:
        return None
    
    existing = session.exec(select(Score).where(Score.idempotency_key == key)).one_or_none()
    if existing is None:
        return None

    # Same request body, 200
    if existing.player_id != data.player_id or existing.value != data.value:
        raise HTTPException(409, "Idempotency-Key reused with a different request")
    
    response.status_code = 200
    return existing

@router.get("/scores", response_model=list[ScorePublic])
def read_scores(
    session: Session = Depends(get_session),
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0)
) -> list[ScorePublic]:
    
    scores = session.exec(select(Score).offset(offset).limit(limit)).all()
    return scores

@router.get("/scores/{score_id}", response_model=ScorePublic)
def read_score(
    score_id: int,
    session: Session = Depends(get_session)
) -> ScorePublic:
    
    score = session.get(Score, score_id)
    if not score:
        raise HTTPException(status_code=404, detail="Score not found")
    return score

@router.post("/scores", response_model=ScorePublic, status_code=201)
def create_score(
    data: ScoreCreate,
    response: Response,
    idempotency_key: str | None = Header(default=None, max_length=255, alias="Idempotency-Key"),
    session: Session = Depends(get_session)
) -> ScorePublic:
    
    existing = _replay(session, idempotency_key, data, response)
    if existing is not None:
        return existing

    # Dev-note: "database check vs validation"
    # - ScoreCreate will handle validation for expected data tyeps
    # - Check the existence of player_id within the db and return 404: player not found

    player = session.get(Player, data.player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")

    score = Score(
        value=data.value,
        idempotency_key=idempotency_key,
        player_id=player.id)
    
    session.add(score)
    try:
        session.commit()
        session.refresh(score)
        return score
    except IntegrityError:
        session.rollback()
        
        existing = _replay(session, idempotency_key, data, response)
        if existing is not None:
            return existing
        
        raise HTTPException(status_code=409, detail="Conflict while saving score.")


@router.get("/players/{player_id}/scores", response_model=list[ScorePublic])
def get_player_scores(player_id: int, session: Session = Depends(get_session)) -> list[ScorePublic]:
    player = session.get(Player, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")
    return player.scores

@router.get("/players/{player_id}/scores/max", response_model=ScorePublic)
def get_player_max_score(
    player_id: int,
    session: Session = Depends(get_session)
) -> ScorePublic:
    player = session.get(Player, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")
    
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