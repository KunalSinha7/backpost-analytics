import uuid
from typing import Literal

from sqlmodel import SQLModel

from app.core.models.event import EventPublic
from app.core.models.frame360 import Frame360Public, ShotFreezeFrameEventPublic

ClipMode = Literal["event", "clip", "possession"]


class MatchClipPublic(SQLModel):
    mode: ClipMode
    label: str
    possession: int | None = None
    trigger_event_id: uuid.UUID | None = None
    events: list[EventPublic]
    frames: list[Frame360Public]
    shot_freeze_frames: list[ShotFreezeFrameEventPublic]
    possession_event_count: int = 0
    clip_event_count: int = 0
    collapsed_receipt_count: int = 0
