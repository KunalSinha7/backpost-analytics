import uuid

from sqlmodel import Session, select

from app.core.models.frame360 import Frame360


class Frame360Repository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_existing_event_ids_for_match(self, match_id: uuid.UUID) -> set[str]:
        return set(
            self.session.exec(
                select(Frame360.event_statsbomb_id).where(Frame360.match_id == match_id)
            ).all()
        )

    def event_ids_by_statsbomb_id(self, match_id: uuid.UUID) -> dict[str, uuid.UUID]:
        """Map this match's event statsbomb ids to their primary keys.

        Lets frame ingest fill `frame360.event_id` as it goes, since events are
        always ingested before frames.
        """
        from app.core.models.event import Event

        return dict(
            self.session.exec(
                select(Event.statsbomb_id, Event.id).where(Event.match_id == match_id)
            ).all()
        )

    def add_batch(self, frames: list[Frame360]) -> None:
        self.session.add_all(frames)
