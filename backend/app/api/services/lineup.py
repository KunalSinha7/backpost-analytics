import uuid

from sqlmodel import Session

from app.api.repositories.lineup import LineupRepository
from app.core.models.lineup import Lineup
from app.core.models.player import Player


class LineupService:
    def __init__(self, session: Session) -> None:
        self.lineup_repo = LineupRepository(session)

    def list_by_match(
        self, match_id: uuid.UUID
    ) -> tuple[list[tuple[Lineup, str, Player]], int]:
        return self.lineup_repo.list_by_match(match_id)
