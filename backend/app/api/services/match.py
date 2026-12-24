import uuid

from sqlmodel import Session

from app.api.repositories.match import MatchRepository
from app.api.sorting import MatchSort, SortOrder
from app.core.models.match import (
    SoccerMatch,
    SoccerMatchDetailPublic,
    SoccerMatchPublic,
)


class MatchService:
    def __init__(self, session: Session) -> None:
        self.repo = MatchRepository(session)

    def list_matches(
        self,
        skip: int = 0,
        limit: int = 100,
        competition_season_id: uuid.UUID | None = None,
        has_events: bool = False,
        team_name: str | None = None,
        team_id: uuid.UUID | None = None,
        sort: MatchSort | None = None,
        order: SortOrder | None = None,
    ) -> tuple[list[tuple[SoccerMatch, str, str]], int, set[uuid.UUID]]:
        return self.repo.list_all(
            skip=skip,
            limit=limit,
            competition_season_id=competition_season_id,
            has_events=has_events,
            team_name=team_name,
            team_id=team_id,
            sort=sort,
            order=order,
        )

    def get_match(self, match_id: uuid.UUID) -> SoccerMatchDetailPublic | None:
        row = self.repo.get(match_id)
        if row is None:
            return None
        match, home_team, away_team, competition_name, season_name, has_events = row
        return SoccerMatchDetailPublic(
            **SoccerMatchPublic.from_row(
                match, home_team, away_team, has_events=has_events
            ).model_dump(),
            competition_name=competition_name,
            season_name=season_name,
        )

    def list_teams(
        self,
        competition_season_id: uuid.UUID | None = None,
        has_events: bool = False,
    ) -> list[str]:
        return self.repo.list_distinct_teams(
            competition_season_id=competition_season_id, has_events=has_events
        )
