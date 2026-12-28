import uuid

from sqlmodel import Session

from app.api.repositories.frame360 import Frame360Repository
from app.core.models.frame360 import Frame360, ShotFreezeFrameEventPublic


class Frame360Service:
    def __init__(self, session: Session) -> None:
        self.frame_repo = Frame360Repository(session)

    def list_by_match(
        self,
        match_id: uuid.UUID,
        skip: int = 0,
        limit: int = 100,
        possession: int | None = None,
        event_ids: list[uuid.UUID] | None = None,
    ) -> tuple[list[Frame360], int]:
        return self.frame_repo.list_by_match(
            match_id,
            skip=skip,
            limit=limit,
            possession=possession,
            event_ids=event_ids,
        )

    def list_shot_freeze_frames(
        self,
        match_id: uuid.UUID,
        possession: int | None = None,
        event_ids: list[uuid.UUID] | None = None,
    ) -> list[ShotFreezeFrameEventPublic]:
        return self.frame_repo.list_shot_freeze_frames(
            match_id,
            possession=possession,
            event_ids=event_ids,
        )
