from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from db import get_session
from model.player import Player, PlayerPublic
from model.score import Score, ScorePublic, ScoreCreate, ScoreUpdate

router = APIRouter(prefix="/score", tags=["score"])

@router.get("", response_model=list[PlayerPublic])
def read_players(session: Session = Depends(get_session), limit: int = 100, offset: int = 0) -> list[Player]:
    players = session.exec(select(Player).offset(offset).limit(limit)).all()
    return players

@router.get("/{player_id}", response_model=PlayerPublic)
def read_player(player_id: int, session: Session = Depends(get_session)) -> Player:
    player = session.get(Player, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")
    return player