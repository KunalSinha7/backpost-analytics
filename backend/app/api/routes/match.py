import logging
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SessionDep
from app.api.services.clip import DEFAULT_MAX_CLIP_EVENTS, ClipService
from app.api.services.match import MatchService
from app.api.sorting import MatchSort, SortOrder
from app.core.models.clip import ClipMode, MatchClipPublic
from app.core.models.match import (
    SoccerMatchDetailPublic,
    SoccerMatchesPublic,
    SoccerMatchPublic,
)

router = APIRouter(prefix="/matches", tags=["soccer"])
logger = logging.getLogger(__name__)


@router.get("/", response_model=SoccerMatchesPublic, operation_id="readMatches")
def read_matches(
    session: SessionDep,
    skip: int = 0,
    limit: int = 100,
    competition_season_id: uuid.UUID | None = None,
    has_events: bool = False,
    team_name: str | None = None,
    team_id: uuid.UUID | None = None,
    sort: MatchSort | None = None,
    order: SortOrder | None = None,
) -> Any:
    rows, count, has_events_ids = MatchService(session).list_matches(
        skip=skip,
        limit=limit,
        competition_season_id=competition_season_id,
        has_events=has_events,
        team_name=team_name,
        team_id=team_id,
        sort=sort,
        order=order,
    )
    return SoccerMatchesPublic(
        data=[
            SoccerMatchPublic.from_row(
                match,
                home_team,
                away_team,
                has_events=match.id in has_events_ids,
            )
            for match, home_team, away_team in rows
        ],
        count=count,
    )


@router.get(
    "/{match_id}", response_model=SoccerMatchDetailPublic, operation_id="readMatch"
)
def read_match(session: SessionDep, match_id: uuid.UUID) -> Any:
    """One match with its team, competition and season names."""
    match = MatchService(session).get_match(match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    return match


@router.get(
    "/{match_id}/clip",
    response_model=MatchClipPublic,
    operation_id="readMatchClip",
)
def read_match_clip(
    session: SessionDep,
    match_id: uuid.UUID,
    event_id: uuid.UUID | None = None,
    mode: ClipMode = "clip",
    possession: int | None = None,
    max_events: int = Query(default=DEFAULT_MAX_CLIP_EVENTS, ge=1, le=60),
) -> Any:
    """Return a single-event, smart 10-15 event clip, or full possession with frames."""
    if event_id is None and possession is None:
        raise HTTPException(
            status_code=400, detail="Provide either event_id or possession"
        )
    if mode == "event" and event_id is None:
        raise HTTPException(status_code=400, detail="mode='event' requires event_id")
    clip = ClipService(session).get_clip(
        match_id,
        event_id=event_id,
        mode=mode,
        possession=possession,
        max_events=max_events,
    )
    if clip is None:
        raise HTTPException(status_code=404, detail="Clip not found")
    return clip
