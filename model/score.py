from pydantic import model_validator
from datetime import UTC, datetime
from typing import Optional, TYPE_CHECKING
from sqlmodel import Field, SQLModel, Relationship


if TYPE_CHECKING:
    from model.player import Player, PlayerCreate

class ScoreBase(SQLModel):
    player_id: int = Field(foreign_key="player.id")
    value: int = Field(index=True)

class Score(ScoreBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    player: "Player" = Relationship(back_populates="scores")

class ScorePublic(ScoreBase):
    id: int
    player: "Player"
    created_at: datetime

class ScoreCreate(ScoreBase):
    value: Optional[int] = None
    player_id: Optional[int] = None
    player: Optional["PlayerCreate"] = None

    @model_validator(mode="after")
    def check_player(self):
        if (self.player_id is None) == (self.player is None):
            raise ValueError("Provide exactly one of 'player_id' or 'player'")
        return self

class ScoreUpdate(ScoreBase):
    player_id: Optional[int] = None
    value: Optional[int] = None