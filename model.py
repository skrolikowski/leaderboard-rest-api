from datetime import UTC, datetime
from typing import Optional
from sqlmodel import Field, SQLModel

class ScoreBase(SQLModel):
    player_id: int
    value: int = Field(index=True)

class Score(ScoreBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

class ScorePublic(ScoreBase):
    id: int
    created_at: datetime

class ScoreCreate(ScoreBase):
    pass

class ScoreUpdate(ScoreBase):
    player_id: Optional[int] = None
    value: Optional[int] = None
