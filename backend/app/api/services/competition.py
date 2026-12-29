from typing import Any

from sqlmodel import Session

from app.api.repositories.competition import (
    CatalogIngestSummary,
    CompetitionRepository,
)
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
    ) -> tuple[list[tuple[CompetitionSeason, Competition, Season, int, int]], int]:
        return self.repo.list_all(
            skip=skip, limit=limit, has_matches=has_matches, has_events=has_events
        )

    def list_catalog(self) -> list[Any]:
        return self.repo.list_catalog()

    def catalog_ingest_summary(self) -> dict[tuple[int, int], CatalogIngestSummary]:
        return self.repo.catalog_ingest_summary()
