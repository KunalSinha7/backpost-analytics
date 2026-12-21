import uuid

from sqlmodel import Session, func, select

from app.core.models.lineup import Lineup


class LineupRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def has_lineups_for_match(self, match_id: uuid.UUID) -> bool:
        count = self.session.exec(
            select(func.count()).select_from(Lineup).where(Lineup.match_id == match_id)
        ).one()
        return count > 0

    def add_batch(self, lineups: list[Lineup]) -> None:
        self.session.add_all(lineups)
