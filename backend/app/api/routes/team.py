import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SessionDep
from app.api.exceptions.team import (
    MatchNotFoundError,
    MatchStatsNotBuiltError,
    TeamNotFoundError,
    TeamNotInMatchError,
)
from app.api.services.team import TeamService
from app.core.models.team import TeamPublic
from app.core.models.team_stats import (
    TeamMatchesPublic,
    TeamMatchPublic,
    TeamStatsPublic,
)

router = APIRouter(prefix="/teams", tags=["soccer"])


@router.get("/{team_id}", response_model=TeamPublic, operation_id="readTeam")
def read_team(session: SessionDep, team_id: uuid.UUID) -> Any:
    team = TeamService(session).get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found")
    return team


@router.get(
    "/{team_id}/stats",
    response_model=TeamStatsPublic,
    operation_id="readTeamSeasonStats",
)
def read_team_season_stats(session: SessionDep, team_id: uuid.UUID) -> Any:
    """A team's stats per competition season, newest first, and over all its
    matches: matches played, wins, draws, losses, goals for and against
    (penalty shootouts excluded), key stats such as passes completed, and each
    event type's total and per-match with its qualifier values (`breakdown`).
    Read from the rows the stats jobs keep current; `career` is null until
    they've run for the team."""
    stats = TeamService(session).get_stats(team_id)
    if stats is None:
        raise HTTPException(status_code=404, detail="Team not found")
    return stats


@router.get(
    "/{team_id}/matches",
    response_model=TeamMatchesPublic,
    operation_id="readTeamMatches",
)
def read_team_matches(
    session: SessionDep,
    team_id: uuid.UUID,
    competition_season_id: uuid.UUID | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
) -> Any:
    """The matches a team played, newest first. Use
    `/teams/{team_id}/matches/{match_id}` for its event counts in one."""
    matches = TeamService(session).list_matches(
        team_id, competition_season_id, skip=skip, limit=limit
    )
    if matches is None:
        raise HTTPException(status_code=404, detail="Team not found")
    return matches


@router.get(
    "/{team_id}/matches/{match_id}",
    response_model=TeamMatchPublic,
    operation_id="readTeamMatch",
)
def read_team_match(
    session: SessionDep, team_id: uuid.UUID, match_id: uuid.UUID
) -> Any:
    """One team in one match: match context, goals, result, key stats, and
    its event counts by type and qualifier value. 404 until the match's stats
    job has run."""
    try:
        return TeamService(session).get_match(team_id, match_id)
    except TeamNotFoundError:
        raise HTTPException(status_code=404, detail="Team not found")
    except MatchNotFoundError:
        raise HTTPException(status_code=404, detail="Match not found")
    except TeamNotInMatchError:
        raise HTTPException(status_code=404, detail="Team did not play in this match")
    except MatchStatsNotBuiltError:
        raise HTTPException(
            status_code=404, detail="Stats for this match are not built yet"
        )
