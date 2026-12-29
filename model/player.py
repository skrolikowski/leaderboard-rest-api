from typing import Annotated, Optional, TYPE_CHECKING
from datetime import datetime
from pydantic import StringConstraints
from sqlmodel import Field, SQLModel, Relationship

if TYPE_CHECKING:
    from model.score import Score

AlphanumericCode = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$")]

class PlayerBase(SQLModel):
    alias: AlphanumericCode = Field(
        index=True,
        unique=True,
        min_length=1,
        max_length=256)

class Player(PlayerBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    scores: list["Score"] = Relationship(back_populates="player")

class PlayerPublic(PlayerBase):
    id: int

class PlayerCreate(PlayerBase):
    pass

class PlayerUpdate(SQLModel):
    alias: Optional[AlphanumericCode] = Field(default=None, min_length=1, max_length=256)

class PlayerRank(SQLModel):
    rank: int
    player_id: int
    alias: str
    score: int
    created_at: datetime

class PlayerRanks(SQLModel):
    player: PlayerRank
    above: list[PlayerRank]
    below: list[PlayerRank]
