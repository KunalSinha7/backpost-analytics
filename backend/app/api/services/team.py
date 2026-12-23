import uuid

from sqlmodel import Session

from app.api.exceptions.team import (
    MatchNotFoundError,
    MatchStatsNotBuiltError,
    TeamNotFoundError,
    TeamNotInMatchError,
)
from app.api.repositories.team import TeamRepository
from app.core.models.team_stats import (
    TeamCompetitionSeasonStatsPublic,
    TeamMatchesPublic,
    TeamMatchPublic,
    TeamStatLine,
    TeamStatsPublic,
    TeamStatsTotals,
    TeamStatTotal,
    TeamTotalsBase,
)


def _per_match(total: float, matches: int) -> float:
    return round(total / matches, 2) if matches else 0.0


def _totals(row: TeamTotalsBase, counts: list[tuple[str, int]]) -> TeamStatsTotals:
    played = row.matches_played
    return TeamStatsTotals(
        **TeamTotalsBase.model_validate(row, from_attributes=True).model_dump(
            exclude={"xg_for", "xg_against"}
        ),
        xg_for=round(row.xg_for, 2),
        xg_against=round(row.xg_against, 2),
        goals_for_per_match=_per_match(row.goals_for, played),
        goals_against_per_match=_per_match(row.goals_against, played),
        xg_for_per_match=_per_match(row.xg_for, played),
        xg_against_per_match=_per_match(row.xg_against, played),
        stats=[
            TeamStatTotal(
                type_name=name, total=total, per_match=_per_match(total, played)
            )
            for name, total in counts
        ],
    )


class TeamService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = TeamRepository(session)

    def get_stats(self, team_id: uuid.UUID) -> TeamStatsPublic | None:
        """Season and career rows, as the rollup jobs left them."""
        team = self.repo.get_by_id(team_id)
        if team is None:
            return None
        counts = self.repo.season_counts(team_id)
        career = self.repo.career_stats(team_id)
        return TeamStatsPublic(
            team_id=team.id,
            team_name=team.name,
            seasons=[
                TeamCompetitionSeasonStatsPublic(
                    competition_season_id=row.competition_season_id,
                    competition_name=competition,
                    season_name=season,
                    **_totals(
                        row, counts.get(row.competition_season_id, [])
                    ).model_dump(),
                )
                for row, competition, season in self.repo.season_stats(team_id)
            ],
            career=(
                _totals(career, self.repo.career_counts(team_id)) if career else None
            ),
        )

    def list_matches(
        self,
        team_id: uuid.UUID,
        competition_season_id: uuid.UUID | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> TeamMatchesPublic | None:
        if self.repo.get_by_id(team_id) is None:
            return None
        data, count = self.repo.list_matches(
            team_id, competition_season_id, skip=skip, limit=limit
        )
        return TeamMatchesPublic(data=data, count=count)

    def get_match(self, team_id: uuid.UUID, match_id: uuid.UUID) -> TeamMatchPublic:
        """Match context and counts from team_match_stats."""
        if self.repo.get_by_id(team_id) is None:
            raise TeamNotFoundError
        match = self.repo.get_match(match_id)
        if match is None:
            raise MatchNotFoundError
        if team_id not in (match.home_team_id, match.away_team_id):
            raise TeamNotInMatchError
        summary = self.repo.match_summary(team_id, match_id)
        if summary is None:
            raise MatchStatsNotBuiltError
        return TeamMatchPublic(
            **summary.model_dump(),
            stats=[
                TeamStatLine(type_name=name, count=count)
                for name, count in self.repo.match_counts(team_id, match_id)
            ],
        )
