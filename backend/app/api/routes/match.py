import logging
import uuid
from typing import Any

from fastapi import APIRouter

from app.api.deps import SessionDep
from app.api.services.match import MatchService
from app.core.models.match import (
    SoccerMatchesPublic,
    SoccerMatchPublic,
    SoccerTeamsPublic,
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
) -> Any:
    rows, count, has_events_ids = MatchService(session).list_matches(
        skip=skip,
        limit=limit,
        competition_season_id=competition_season_id,
        has_events=has_events,
        team_name=team_name,
        team_id=team_id,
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


@router.get("/teams", response_model=SoccerTeamsPublic, operation_id="readMatchTeams")
def read_match_teams(
    session: SessionDep,
    competition_season_id: uuid.UUID | None = None,
    has_events: bool = False,
) -> Any:
    teams = MatchService(session).list_teams(
        competition_season_id=competition_season_id, has_events=has_events
    )
    return SoccerTeamsPublic(data=teams)
