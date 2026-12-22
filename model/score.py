from datetime import UTC, datetime
from sqlmodel import Field, SQLModel, Relationship

from model.player import Player, PlayerPublic

class ScoreBase(SQLModel):
    player_id: int = Field(foreign_key="player.id")
    value: int = Field(index=True, ge=0, le=5000)

class Score(ScoreBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    player: Player = Relationship(back_populates="scores")
    idempotency_key: str | None = Field(default=None, unique=True)

class ScorePublic(ScoreBase):
    id: int
    player: PlayerPublic
    created_at: datetime

class ScoreCreate(ScoreBase):
    pass