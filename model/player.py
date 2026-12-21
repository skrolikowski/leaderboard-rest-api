from typing import Optional, TYPE_CHECKING
from sqlmodel import Field, SQLModel, Relationship

if TYPE_CHECKING:
    from model.score import Score

class PlayerBase(SQLModel):
    alias: str = Field(index=True, unique=True)

class Player(PlayerBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    scores: list["Score"] = Relationship(back_populates="player")

class PlayerPublic(PlayerBase):
    id: int
    alias: str

class PlayerCreate(PlayerBase):
    pass

class PlayerUpdate(PlayerBase):
    alias: Optional[str] = None