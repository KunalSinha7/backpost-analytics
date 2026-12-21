import logging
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


@router.get(
    "/available",
    response_model=list[StatsBombCompetition],
    operation_id="getAvailableCompetitions",
)
def get_available_competitions() -> list[StatsBombCompetition]:
    """Returns the full StatsBomb open data competition catalog."""
    import math
    import warnings

    from statsbombpy import sb  # type: ignore[import-untyped]

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        df = sb.competitions()

    result = []
    for _, row in df.iterrows():
        val = row.get("match_available_360")
        has_360 = (
            val is not None
            and not (isinstance(val, float) and math.isnan(val))
            and str(val) not in ("", "nan", "None")
        )
        result.append(
            StatsBombCompetition(
                competition_id=int(row["competition_id"]),
                competition_name=str(row["competition_name"]),
                country_name=str(row["country_name"]),
                season_id=int(row["season_id"]),
                season_name=str(row["season_name"]),
                has_360=bool(has_360),
            )
        )

    return sorted(result, key=lambda x: (x.competition_name, x.season_name))
