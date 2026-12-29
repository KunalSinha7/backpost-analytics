import logging
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlmodel import SQLModel

from app.api.deps import SessionDep, get_current_active_superuser
from app.api.services.competition import CompetitionService
from app.core.models import User
from app.core.models.competition import CompetitionPublic, CompetitionsPublic
from app.core.models.job import JobPublic
from app.core.services.job import JobService

router = APIRouter(prefix="/competitions", tags=["soccer"])
logger = logging.getLogger(__name__)
SuperuserDep = Annotated[User, Depends(get_current_active_superuser)]


@router.get("/", response_model=CompetitionsPublic, operation_id="readCompetitions")
def read_competitions(
    session: SessionDep,
    skip: int = 0,
    limit: int = 100,
    has_matches: bool = False,
    has_events: bool = False,
) -> Any:
    rows, count = CompetitionService(session).list_competitions(
        skip=skip, limit=limit, has_matches=has_matches, has_events=has_events
    )
    return CompetitionsPublic(
        data=[
            CompetitionPublic.from_row(
                edition,
                competition,
                season,
                match_count=match_count,
                event_match_count=event_match_count,
            )
            for edition, competition, season, match_count, event_match_count in rows
        ],
        count=count,
    )


@router.post(
    "/ingest",
    status_code=202,
    response_model=JobPublic,
    operation_id="ingestSoccerData",
)
def ingest_soccer_data(session: SessionDep, _current_user: SuperuserDep) -> Any:
    """Queue a competitions + matches ingest for the worker.

    Returns the job; poll `GET /soccer/jobs/{id}` for its status.
    If an identical ingest is already queued, that job is returned instead.
    """
    job = JobService(session).enqueue_ingest_competitions()
    session.commit()
    return job


class StatsBombCompetition(SQLModel):
    competition_id: int
    competition_name: str
    country_name: str
    season_id: int
    season_name: str
    has_360: bool
    last_ingested_at: datetime | None = None
    ingested_match_count: int = 0
    match_count: int = 0


@router.get(
    "/available",
    response_model=list[StatsBombCompetition],
    operation_id="getAvailableCompetitions",
)
def get_available_competitions(session: SessionDep) -> list[StatsBombCompetition]:
    """Returns the StatsBomb open data competition catalog, as last synced by
    the worker (`POST /competitions/available/refresh` syncs it again)."""
    service = CompetitionService(session)
    summaries = service.catalog_ingest_summary()
    result = []
    for row in service.list_catalog():
        competition_id = row["competition_id"]
        season_id = row["season_id"]
        summary = summaries.get((competition_id, season_id))
        result.append(
            StatsBombCompetition(
                competition_id=competition_id,
                competition_name=row["competition_name"],
                country_name=row["country_name"],
                season_id=season_id,
                season_name=row["season_name"],
                has_360=bool(row.get("match_available_360")),
                last_ingested_at=summary.last_ingested_at if summary else None,
                ingested_match_count=summary.ingested_match_count if summary else 0,
                match_count=summary.match_count if summary else 0,
            )
        )
    return sorted(result, key=lambda x: (x.competition_name, x.season_name))


@router.post(
    "/available/refresh",
    status_code=202,
    response_model=JobPublic,
    operation_id="refreshAvailableCompetitions",
)
def refresh_available_competitions(
    session: SessionDep, _current_user: SuperuserDep
) -> Any:
    """Queue a sync of the StatsBomb competition catalog for the worker.

    Returns the job; poll `GET /soccer/jobs/{id}` for its status.
    If a sync is already queued, that job is returned instead.
    """
    job = JobService(session).enqueue_sync_catalog()
    session.commit()
    return job
