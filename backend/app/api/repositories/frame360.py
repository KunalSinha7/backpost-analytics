import uuid

from sqlmodel import Session, func, select

from app.core.models.frame360 import Frame360


class Frame360Repository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_by_match(
        self, match_id: uuid.UUID, skip: int = 0, limit: int = 100
    ) -> tuple[list[Frame360], int]:
        count = self.session.exec(
            select(func.count())
            .select_from(Frame360)
            .where(Frame360.match_id == match_id)
        ).one()
        frames = self.session.exec(
            select(Frame360)
            .where(Frame360.match_id == match_id)
            .offset(skip)
            .limit(limit)
        ).all()
        return list(frames), count
