import uuid

from sqlalchemy import JSON
from sqlmodel import Field, SQLModel


class Frame360Base(SQLModel):
    match_id: uuid.UUID = Field(
        foreign_key="soccer_match.id", index=True, ondelete="CASCADE"
    )
    event_statsbomb_id: str = Field(max_length=36, index=True)
    visible_area: list = Field(default_factory=list, sa_type=JSON)
    freeze_frame: list = Field(default_factory=list, sa_type=JSON)


class Frame360(Frame360Base, table=True):
    __tablename__ = "frame360"  # type: ignore[assignment]
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # SET NULL, not CASCADE: replacing a match's events keeps its frames, which
    # the transform then links to the new events.
    event_id: uuid.UUID | None = Field(
        default=None, foreign_key="event.id", unique=True, ondelete="SET NULL"
    )


class Frame360Public(Frame360Base):
    id: uuid.UUID


class Frames360Public(SQLModel):
    data: list[Frame360Public]
    count: int


class ShotFreezePlayerPublic(SQLModel):
    player_id: uuid.UUID | None = None
    player_name: str | None = None
    jersey_number: int | None = None
    location_x: float
    location_y: float
    is_teammate: bool
    is_keeper: bool


class ShotFreezeFrameEventPublic(SQLModel):
    event_id: uuid.UUID
    event_statsbomb_id: str
    players: list[ShotFreezePlayerPublic]


class ShotFreezeFramesPublic(SQLModel):
    data: list[ShotFreezeFrameEventPublic]
    count: int
