import uuid
from typing import Any

from fastapi import APIRouter

from app.api.deps import SessionDep
from app.api.services.lineup import LineupService
from app.core.models.lineup import LineupPublic, LineupsPublic

router = APIRouter(prefix="/lineups", tags=["soccer"])


@router.get("/", response_model=LineupsPublic, operation_id="readLineups")
def read_lineups(session: SessionDep, match_id: uuid.UUID) -> Any:
    rows, count = LineupService(session).list_by_match(match_id)
    return LineupsPublic(
        data=[
            LineupPublic.from_row(lineup, team_name, player)
            for lineup, team_name, player in rows
        ],
        count=count,
    )
