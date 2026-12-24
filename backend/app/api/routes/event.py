import logging
import uuid
from typing import Any

from fastapi import APIRouter, Query

from app.api.deps import SessionDep, SuperuserDep
from app.api.services.event import EventService
from app.api.sorting import EventSort, SortOrder
from app.core.models.event import EventPublic, EventsPublic
from app.core.models.job import JobPublic
from app.core.services.job import JobService

router = APIRouter(prefix="/events", tags=["soccer"])
logger = logging.getLogger(__name__)


@router.get("/", response_model=EventsPublic, operation_id="readEvents")
def read_events(
    session: SessionDep,
    match_id: uuid.UUID,
    skip: int = Query(default=0, ge=0),
    # A whole match in one page: the frontend loads all of a match's events.
    limit: int = Query(default=10000, ge=1, le=10000),
    type_name: str | None = None,
    team: str | None = None,
    period: int | None = None,
    player: str | None = None,
    possession: int | None = None,
    team_id: uuid.UUID | None = None,
    sort: EventSort | None = None,
    order: SortOrder | None = None,
) -> Any:
    events, count, names = EventService(session).list_by_match(
        match_id,
        skip=skip,
        limit=limit,
        type_name=type_name,
        team=team,
        period=period,
        player=player,
        possession=possession,
        team_id=team_id,
        sort=sort,
        order=order,
    )
    return EventsPublic(
        data=[EventPublic.from_row(e, names) for e in events],
        count=count,
    )


@router.post(
    "/ingest", status_code=202, response_model=JobPublic, operation_id="ingestEvents"
)
def ingest_events(
    session: SessionDep,
    _current_user: SuperuserDep,
    competition_statsbomb_id: int = 43,
    season_id: int = 3,
) -> Any:
    """Queue an events, lineups and 360 frames ingest for one competition season.

    Returns the job; poll `GET /soccer/jobs/{id}` for its status.
    If an identical ingest is already queued, that job is returned instead.
    """
    job = JobService(session).enqueue_ingest_events(competition_statsbomb_id, season_id)
    session.commit()
    return job
