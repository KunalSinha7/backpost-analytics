from typing import Any

from sqlmodel import Session

from app.api.repositories.competition import CompetitionRepository
from app.api.sorting import CompetitionSort, SortOrder
from app.core.models.competition import Competition, CompetitionSeason, Season


class CompetitionService:
    def __init__(self, session: Session) -> None:
        self.repo = CompetitionRepository(session)

    def list_competitions(
        self,
        skip: int = 0,
        limit: int = 100,
        has_matches: bool = False,
        has_events: bool = False,
        sort: CompetitionSort | None = None,
        order: SortOrder | None = None,
    ) -> tuple[list[tuple[CompetitionSeason, Competition, Season, int, int]], int]:
        return self.repo.list_all(
            skip=skip,
            limit=limit,
            has_matches=has_matches,
            has_events=has_events,
            sort=sort,
            order=order,
        )

    def list_catalog(self) -> list[Any]:
        return self.repo.list_catalog()
