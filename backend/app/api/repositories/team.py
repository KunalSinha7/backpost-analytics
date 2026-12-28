import uuid
from typing import Any, cast

from sqlalchemy import func
from sqlalchemy import select as sa_select
from sqlalchemy.orm import aliased
from sqlmodel import Session, col, select

from app.api.repositories.ordering import newest_season_first
from app.core.models.competition import Competition, CompetitionSeason, Season
from app.core.models.match import SoccerMatch
from app.core.models.team import Team
from app.core.models.team_stats import (
    TeamCareerEventCount,
    TeamCareerKeyStatValue,
    TeamCareerMetric,
    TeamCareerStats,
    TeamCompetitionSeasonEventCount,
    TeamCompetitionSeasonKeyStatValue,
    TeamCompetitionSeasonMetric,
    TeamCompetitionSeasonStats,
    TeamMatchEventCount,
    TeamMatchKeyStatValue,
    TeamMatchMetric,
    TeamMatchStats,
    TeamMatchSummary,
)


class TeamRepository:
    """Reads of the team calculated tables: nothing aggregated per request."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_id(self, team_id: uuid.UUID) -> Team | None:
        return self.session.get(Team, team_id)

    def get_match(self, match_id: uuid.UUID) -> SoccerMatch | None:
        return self.session.get(SoccerMatch, match_id)

    def season_stats(
        self, team_id: uuid.UUID
    ) -> list[tuple[TeamCompetitionSeasonStats, str, str]]:
        """Season rows with competition and season names, newest first."""
        rows = self.session.exec(
            select(TeamCompetitionSeasonStats, Competition.name, Season.name)
            .join(
                CompetitionSeason,
                col(CompetitionSeason.id)
                == col(TeamCompetitionSeasonStats.competition_season_id),
            )
            .join(
                Competition,
                col(Competition.id) == col(CompetitionSeason.competition_id),
            )
            .join(Season, col(Season.id) == col(CompetitionSeason.season_id))
            .where(col(TeamCompetitionSeasonStats.team_id) == team_id)
            .order_by(*newest_season_first(col(Season.name)), col(Competition.name))
        ).all()
        return [(row, competition, season) for row, competition, season in rows]

    def season_counts(
        self, team_id: uuid.UUID
    ) -> dict[uuid.UUID, list[tuple[str, str, str, int]]]:
        """Event count rows by competition season, most frequent first."""
        counts: dict[uuid.UUID, list[tuple[str, str, str, int]]] = {}
        for row in self.session.exec(
            select(TeamCompetitionSeasonEventCount)
            .where(col(TeamCompetitionSeasonEventCount.team_id) == team_id)
            .order_by(
                col(TeamCompetitionSeasonEventCount.count).desc(),
                col(TeamCompetitionSeasonEventCount.type_name),
                col(TeamCompetitionSeasonEventCount.qualifier),
                col(TeamCompetitionSeasonEventCount.value),
            )
        ).all():
            counts.setdefault(row.competition_season_id, []).append(
                (row.type_name, row.qualifier, row.value, row.count)
            )
        return counts

    def season_key_stats(self, team_id: uuid.UUID) -> dict[uuid.UUID, dict[str, int]]:
        """Stored key stat totals by competition season."""
        stored: dict[uuid.UUID, dict[str, int]] = {}
        for row in self.session.exec(
            select(TeamCompetitionSeasonKeyStatValue).where(
                col(TeamCompetitionSeasonKeyStatValue.team_id) == team_id
            )
        ).all():
            stored.setdefault(row.competition_season_id, {})[row.name] = row.total
        return stored

    def career_key_stats(self, team_id: uuid.UUID) -> dict[str, int]:
        rows = self.session.exec(
            select(TeamCareerKeyStatValue).where(
                col(TeamCareerKeyStatValue.team_id) == team_id
            )
        ).all()
        return {row.name: row.total for row in rows}

    def match_key_stats(
        self, team_id: uuid.UUID, match_id: uuid.UUID
    ) -> dict[str, int]:
        rows = self.session.exec(
            select(TeamMatchKeyStatValue).where(
                col(TeamMatchKeyStatValue.team_id) == team_id,
                col(TeamMatchKeyStatValue.match_id) == match_id,
            )
        ).all()
        return {row.name: row.total for row in rows}

    def season_metrics(self, team_id: uuid.UUID) -> dict[uuid.UUID, dict[str, float]]:
        """Stored metric totals by competition season."""
        stored: dict[uuid.UUID, dict[str, float]] = {}
        for row in self.session.exec(
            select(TeamCompetitionSeasonMetric).where(
                col(TeamCompetitionSeasonMetric.team_id) == team_id
            )
        ).all():
            stored.setdefault(row.competition_season_id, {})[row.name] = row.total
        return stored

    def career_metrics(self, team_id: uuid.UUID) -> dict[str, float]:
        rows = self.session.exec(
            select(TeamCareerMetric).where(col(TeamCareerMetric.team_id) == team_id)
        ).all()
        return {row.name: row.total for row in rows}

    def match_metrics(
        self, team_id: uuid.UUID, match_id: uuid.UUID
    ) -> dict[str, float]:
        rows = self.session.exec(
            select(TeamMatchMetric).where(
                col(TeamMatchMetric.team_id) == team_id,
                col(TeamMatchMetric.match_id) == match_id,
            )
        ).all()
        return {row.name: row.total for row in rows}

    def career_stats(self, team_id: uuid.UUID) -> TeamCareerStats | None:
        return self.session.get(TeamCareerStats, team_id)

    def career_counts(self, team_id: uuid.UUID) -> list[tuple[str, str, str, int]]:
        rows = self.session.exec(
            select(TeamCareerEventCount)
            .where(col(TeamCareerEventCount.team_id) == team_id)
            .order_by(
                col(TeamCareerEventCount.count).desc(),
                col(TeamCareerEventCount.type_name),
                col(TeamCareerEventCount.qualifier),
                col(TeamCareerEventCount.value),
            )
        ).all()
        return [(row.type_name, row.qualifier, row.value, row.count) for row in rows]

    def list_matches(
        self,
        team_id: uuid.UUID,
        competition_season_id: uuid.UUID | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[TeamMatchSummary], int]:
        """The matches the team has a stats row for, newest first."""
        stmt = self._matches().where(col(TeamMatchStats.team_id) == team_id)
        count_stmt = (
            select(func.count())
            .select_from(TeamMatchStats)
            .where(col(TeamMatchStats.team_id) == team_id)
        )
        if competition_season_id is not None:
            stmt = stmt.where(
                col(TeamMatchStats.competition_season_id) == competition_season_id
            )
            count_stmt = count_stmt.where(
                col(TeamMatchStats.competition_season_id) == competition_season_id
            )
        rows = self.session.execute(
            stmt.order_by(
                col(SoccerMatch.match_date).desc(),
                col(SoccerMatch.kick_off).desc().nulls_last(),
                col(SoccerMatch.id),
            )
            .offset(skip)
            .limit(limit)
        ).all()
        return [_summary(row) for row in rows], self.session.exec(count_stmt).one()

    def match_summary(
        self, team_id: uuid.UUID, match_id: uuid.UUID
    ) -> TeamMatchSummary | None:
        row = self.session.execute(
            self._matches().where(
                col(TeamMatchStats.team_id) == team_id,
                col(TeamMatchStats.match_id) == match_id,
            )
        ).first()
        return None if row is None else _summary(row)

    def match_counts(
        self, team_id: uuid.UUID, match_id: uuid.UUID
    ) -> list[tuple[str, str, str, int]]:
        rows = self.session.exec(
            select(TeamMatchEventCount)
            .where(
                col(TeamMatchEventCount.team_id) == team_id,
                col(TeamMatchEventCount.match_id) == match_id,
            )
            .order_by(
                col(TeamMatchEventCount.count).desc(),
                col(TeamMatchEventCount.type_name),
                col(TeamMatchEventCount.qualifier),
                col(TeamMatchEventCount.value),
            )
        ).all()
        return [(row.type_name, row.qualifier, row.value, row.count) for row in rows]

    def _matches(self) -> Any:
        """Stats rows joined to their match, competition, season and teams."""
        team = cast(Any, aliased(Team))
        opponent = cast(Any, aliased(Team))
        # SQLAlchemy's select: sqlmodel's is typed for at most four columns.
        return (
            sa_select(
                TeamMatchStats,
                col(SoccerMatch.match_date),
                col(Competition.name),
                col(Season.name),
                team.name,
                opponent.name,
            )
            .join(SoccerMatch, col(SoccerMatch.id) == col(TeamMatchStats.match_id))
            .join(
                CompetitionSeason,
                col(CompetitionSeason.id) == col(TeamMatchStats.competition_season_id),
            )
            .join(
                Competition,
                col(Competition.id) == col(CompetitionSeason.competition_id),
            )
            .join(Season, col(Season.id) == col(CompetitionSeason.season_id))
            .join(team, team.id == col(TeamMatchStats.team_id))
            .join(opponent, opponent.id == col(TeamMatchStats.opponent_id))
        )


def _summary(row: Any) -> TeamMatchSummary:
    stats, match_date, competition, season, team, opponent = row
    return TeamMatchSummary(
        match_id=stats.match_id,
        match_date=match_date,
        competition_season_id=stats.competition_season_id,
        competition_name=competition,
        season_name=season,
        team_id=stats.team_id,
        team_name=team,
        opponent_id=stats.opponent_id,
        opponent_name=opponent,
        is_home=stats.is_home,
        goals_for=stats.goals_for,
        goals_against=stats.goals_against,
        result=stats.result,
        xg_for=round(stats.xg_for, 2),
        xg_against=round(stats.xg_against, 2),
    )
