from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from db import get_session
from model.player import Player, PlayerPublic, PlayerCreate
from sqlalchemy.exc import IntegrityError

router = APIRouter(prefix="/players", tags=["player"])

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

## TODO
# Players can no longer be created. Now that scores can't create players, nothing in routes/player.py does it either. It only has GETs. You need a POST /player route that returns 201 and gives a 409 on a duplicate alias, or you can't submit scores to a fresh database.

@router.post("", response_model=PlayerPublic, status_code=201)
def create_player(data: PlayerCreate, session: Session = Depends(get_session)) -> Player:
    player = Player.model_validate(data)
    # session.add(player)
    # session.commit()
    # session.refresh(player)
    # return player
    try:
        session.add(player)
        session.commit()
        session.refresh(player)
        return player
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Player with alias already exists.",
        )