import uuid

from sqlmodel import Session

from app.api.repositories.event import EventRepository
from app.api.sorting import EventSort, SortOrder
from app.core.models.event import Event


class EventService:
    def __init__(self, session: Session) -> None:
        self.event_repo = EventRepository(session)

    def list_by_match(
        self,
        match_id: uuid.UUID,
        skip: int = 0,
        limit: int = 10000,
        type_name: str | None = None,
        team: str | None = None,
        period: int | None = None,
        player: str | None = None,
        possession: int | None = None,
        team_id: uuid.UUID | None = None,
        sort: EventSort | None = None,
        order: SortOrder | None = None,
    ) -> tuple[list[Event], int, dict[uuid.UUID, str]]:
        return self.event_repo.list_by_match(
            match_id,
            skip=skip,
            limit=limit,
            type_name=type_name,
            team=team,
            period=period,
            player=player,
            possession=possession,
            team_id=team_id,
            sort=sort,
            order=order,
        )
