import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SessionDep
from app.api.exceptions.player import (
    MatchNotFoundError,
    MatchStatsNotBuiltError,
    NotInLineupError,
    PlayerNotFoundError,
)
from app.api.services.player import PlayerService
from app.api.sorting import PlayerSort, SortOrder
from app.core.models.player import PlayerPublic, PlayersPublic
from app.core.models.player_stats import (
    PlayerMatchesPublic,
    PlayerMatchPublic,
    PlayerStatsPublic,
)

router = APIRouter(prefix="/players", tags=["soccer"])


@router.get("/", response_model=PlayersPublic, operation_id="readPlayers")
def read_players(
    session: SessionDep,
    skip: int = 0,
    limit: int = 100,
    name_search: str | None = None,
    sort: PlayerSort | None = None,
    order: SortOrder | None = None,
) -> Any:
    rows, count = PlayerService(session).list_players(
        skip=skip, limit=limit, name_search=name_search, sort=sort, order=order
    )
    return PlayersPublic(
        data=[
            PlayerPublic.model_validate(player).model_copy(
                update={"match_count": match_count}
            )
            for player, match_count in rows
        ],
        count=count,
    )


@router.get("/{player_id}", response_model=PlayerPublic, operation_id="readPlayer")
def read_player(session: SessionDep, player_id: uuid.UUID) -> Any:
    """One player, with the number of matches they're in the lineup for."""
    player = PlayerService(session).get_player(player_id)
    if player is None:
        raise HTTPException(status_code=404, detail="Player not found")
    return player


@router.get(
    "/{player_id}/stats",
    response_model=PlayerStatsPublic,
    operation_id="readPlayerSeasonStats",
)
def read_player_season_stats(session: SessionDep, player_id: uuid.UUID) -> Any:
    """A player's stats per competition season, newest first, and over their
    career: appearances, minutes, key stats such as passes completed, and each
    event type's total, per-90 and per-match with its qualifier values
    (`breakdown`). Read from the rows the stats jobs keep current; `career` is
    null until they've run for the player."""
    stats = PlayerService(session).get_stats(player_id)
    if stats is None:
        raise HTTPException(status_code=404, detail="Player not found")
    return stats


@router.get(
    "/{player_id}/matches",
    response_model=PlayerMatchesPublic,
    operation_id="readPlayerMatches",
)
def read_player_matches(
    session: SessionDep,
    player_id: uuid.UUID,
    competition_season_id: uuid.UUID | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
) -> Any:
    """The matches a player is in the lineup for, newest first. Use
    `/players/{player_id}/matches/{match_id}` for what they did in one."""
    matches = PlayerService(session).list_matches(
        player_id, competition_season_id, skip=skip, limit=limit
    )
    if matches is None:
        raise HTTPException(status_code=404, detail="Player not found")
    return matches


@router.get(
    "/{player_id}/matches/{match_id}",
    response_model=PlayerMatchPublic,
    operation_id="readPlayerMatch",
)
def read_player_match(
    session: SessionDep, player_id: uuid.UUID, match_id: uuid.UUID
) -> Any:
    """Everything one player did in one match: match context, stints,
    minutes, their events in order, key stats, and event counts with per-90
    and qualifier values. An unused
    substitute has 0 minutes and no stints. 404 until the match's stats job
    has run."""
    try:
        return PlayerService(session).get_match(player_id, match_id)
    except PlayerNotFoundError:
        raise HTTPException(status_code=404, detail="Player not found")
    except MatchNotFoundError:
        raise HTTPException(status_code=404, detail="Match not found")
    except NotInLineupError:
        raise HTTPException(
            status_code=404, detail="Player is not in this match's lineup"
        )
    except MatchStatsNotBuiltError:
        # frontend/src/hooks/usePlayer.ts matches this detail; reword both.
        raise HTTPException(
            status_code=404, detail="Stats for this match are not built yet"
        )
