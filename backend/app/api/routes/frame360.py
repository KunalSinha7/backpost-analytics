import uuid
from typing import Any

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.api.services.frame360 import Frame360Service
from app.core.models.frame360 import (
    Frame360Public,
    Frames360Public,
    ShotFreezeFramesPublic,
)

router = APIRouter(prefix="/frames", tags=["soccer"])


@router.get("/", response_model=Frames360Public, operation_id="readFrames")
def read_frames(
    session: SessionDep,
    match_id: uuid.UUID,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=5000),
    possession: int | None = None,
    event_ids: list[uuid.UUID] | None = Query(default=None),
) -> Any:
    rows, count = Frame360Service(session).list_by_match(
        match_id,
        skip=skip,
        limit=limit,
        possession=possession,
        event_ids=event_ids,
    )
    return Frames360Public(
        data=[Frame360Public.model_validate(r) for r in rows],
        count=count,
    )


@router.get(
    "/shots",
    response_model=ShotFreezeFramesPublic,
    operation_id="readShotFreezeFrames",
)
def read_shot_freeze_frames(
    session: SessionDep,
    match_id: uuid.UUID,
    possession: int | None = None,
    event_ids: list[uuid.UUID] | None = Query(default=None),
) -> Any:
    data = Frame360Service(session).list_shot_freeze_frames(
        match_id,
        possession=possession,
        event_ids=event_ids,
    )
    return ShotFreezeFramesPublic(data=data, count=len(data))
