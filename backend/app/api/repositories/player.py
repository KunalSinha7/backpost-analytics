import uuid
from typing import Any, cast

from sqlalchemy import case, func
from sqlalchemy import select as sa_select
from sqlalchemy.orm import aliased
from sqlmodel import Session, col, select

from app.api.repositories.ordering import newest_season_first, sort_clauses
from app.api.sorting import PlayerSort, SortOrder
from app.core.models.competition import Competition, CompetitionSeason, Season
from app.core.models.lineup import Lineup
from app.core.models.lineup_position import LineupPosition
from app.core.models.match import SoccerMatch
from app.core.models.player import Player
from app.core.models.player_stats import (
    PlayerCareerEventCount,
    PlayerCareerKeyStatValue,
    PlayerCareerMetric,
    PlayerCareerStats,
    PlayerCompetitionSeasonEventCount,
    PlayerCompetitionSeasonKeyStatValue,
    PlayerCompetitionSeasonMetric,
    PlayerCompetitionSeasonStats,
    PlayerMatchEventCount,
    PlayerMatchKeyStatValue,
    PlayerMatchMetric,
    PlayerMatchStats,
    PlayerMatchSummary,
    PlayerStint,
)
from app.core.models.position import Position
from app.core.models.team import Team


class PlayerRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_all(
        self,
        skip: int = 0,
        limit: int = 100,
        name_search: str | None = None,
        sort: PlayerSort | None = None,
        order: SortOrder | None = None,
    ) -> tuple[list[tuple[Player, int]], int]:
        count_stmt = select(func.count()).select_from(Player)
        if name_search:
            count_stmt = count_stmt.where(col(Player.name).ilike(f"%{name_search}%"))
        count = self.session.exec(count_stmt).one()

        match_count = func.count(col(Lineup.id))
        stmt = (
            select(Player, match_count.label("match_count"))
            .outerjoin(
                Lineup,
                col(Lineup.player_id) == col(Player.id),
            )
            .group_by(col(Player.id))
            .order_by(
                *sort_clauses(
                    {
                        "name": col(Player.name),
                        "nationality": col(Player.nationality),
                        "statsbomb_id": col(Player.statsbomb_id),
                        "match_count": match_count,
                    },
                    sort,
                    order,
                    default=[col(Player.name)],
                    tiebreakers=[col(Player.id)],
                )
            )
            .offset(skip)
            .limit(limit)
        )
        if name_search:
            stmt = stmt.where(col(Player.name).ilike(f"%{name_search}%"))

        rows = self.session.exec(stmt).all()
        # Session-attached ORM row, not a `Player.model_validate` copy — see the
        # note in CompetitionRepository.list_all.
        return [(player, match_count) for player, match_count in rows], count

    def get_by_id(self, player_id: uuid.UUID) -> Player | None:
        return self.session.get(Player, player_id)

    def match_count(self, player_id: uuid.UUID) -> int:
        return self.session.exec(
            select(func.count())
            .select_from(Lineup)
            .where(col(Lineup.player_id) == player_id)
        ).one()

    def get_match(self, match_id: uuid.UUID) -> SoccerMatch | None:
        return self.session.get(SoccerMatch, match_id)

    # ── Calculated layer: read only, nothing aggregated per request ──────────

    def season_stats(
        self, player_id: uuid.UUID
    ) -> list[tuple[PlayerCompetitionSeasonStats, str, str]]:
        """Season rows with competition and season names, newest first."""
        rows = self.session.exec(
            select(PlayerCompetitionSeasonStats, Competition.name, Season.name)
            .join(
                CompetitionSeason,
                col(CompetitionSeason.id)
                == col(PlayerCompetitionSeasonStats.competition_season_id),
            )
            .join(
                Competition,
                col(Competition.id) == col(CompetitionSeason.competition_id),
            )
            .join(Season, col(Season.id) == col(CompetitionSeason.season_id))
            .where(col(PlayerCompetitionSeasonStats.player_id) == player_id)
            .order_by(*newest_season_first(col(Season.name)), col(Competition.name))
        ).all()
        return [(row, competition, season) for row, competition, season in rows]

    def season_counts(
        self, player_id: uuid.UUID
    ) -> dict[uuid.UUID, list[tuple[str, str, str, int]]]:
        """Event count rows by competition season, most frequent first."""
        counts: dict[uuid.UUID, list[tuple[str, str, str, int]]] = {}
        for row in self.session.exec(
            select(PlayerCompetitionSeasonEventCount)
            .where(col(PlayerCompetitionSeasonEventCount.player_id) == player_id)
            .order_by(
                col(PlayerCompetitionSeasonEventCount.count).desc(),
                col(PlayerCompetitionSeasonEventCount.type_name),
                col(PlayerCompetitionSeasonEventCount.qualifier),
                col(PlayerCompetitionSeasonEventCount.value),
            )
        ).all():
            counts.setdefault(row.competition_season_id, []).append(
                (row.type_name, row.qualifier, row.value, row.count)
            )
        return counts

    def season_key_stats(self, player_id: uuid.UUID) -> dict[uuid.UUID, dict[str, int]]:
        """Stored key stat totals by competition season."""
        stored: dict[uuid.UUID, dict[str, int]] = {}
        for row in self.session.exec(
            select(PlayerCompetitionSeasonKeyStatValue).where(
                col(PlayerCompetitionSeasonKeyStatValue.player_id) == player_id
            )
        ).all():
            stored.setdefault(row.competition_season_id, {})[row.name] = row.total
        return stored

    def career_key_stats(self, player_id: uuid.UUID) -> dict[str, int]:
        rows = self.session.exec(
            select(PlayerCareerKeyStatValue).where(
                col(PlayerCareerKeyStatValue.player_id) == player_id
            )
        ).all()
        return {row.name: row.total for row in rows}

    def match_key_stats(
        self, player_id: uuid.UUID, match_id: uuid.UUID
    ) -> dict[str, int]:
        rows = self.session.exec(
            select(PlayerMatchKeyStatValue).where(
                col(PlayerMatchKeyStatValue.player_id) == player_id,
                col(PlayerMatchKeyStatValue.match_id) == match_id,
            )
        ).all()
        return {row.name: row.total for row in rows}

    def season_metrics(self, player_id: uuid.UUID) -> dict[uuid.UUID, dict[str, float]]:
        """Stored metric totals by competition season."""
        stored: dict[uuid.UUID, dict[str, float]] = {}
        for row in self.session.exec(
            select(PlayerCompetitionSeasonMetric).where(
                col(PlayerCompetitionSeasonMetric.player_id) == player_id
            )
        ).all():
            stored.setdefault(row.competition_season_id, {})[row.name] = row.total
        return stored

    def career_metrics(self, player_id: uuid.UUID) -> dict[str, float]:
        rows = self.session.exec(
            select(PlayerCareerMetric).where(
                col(PlayerCareerMetric.player_id) == player_id
            )
        ).all()
        return {row.name: row.total for row in rows}

    def match_metrics(
        self, player_id: uuid.UUID, match_id: uuid.UUID
    ) -> dict[str, float]:
        rows = self.session.exec(
            select(PlayerMatchMetric).where(
                col(PlayerMatchMetric.player_id) == player_id,
                col(PlayerMatchMetric.match_id) == match_id,
            )
        ).all()
        return {row.name: row.total for row in rows}

    def career_stats(self, player_id: uuid.UUID) -> PlayerCareerStats | None:
        return self.session.get(PlayerCareerStats, player_id)

    def career_counts(self, player_id: uuid.UUID) -> list[tuple[str, str, str, int]]:
        rows = self.session.exec(
            select(PlayerCareerEventCount)
            .where(col(PlayerCareerEventCount.player_id) == player_id)
            .order_by(
                col(PlayerCareerEventCount.count).desc(),
                col(PlayerCareerEventCount.type_name),
                col(PlayerCareerEventCount.qualifier),
                col(PlayerCareerEventCount.value),
            )
        ).all()
        return [(row.type_name, row.qualifier, row.value, row.count) for row in rows]

    def list_matches(
        self,
        player_id: uuid.UUID,
        competition_season_id: uuid.UUID | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[PlayerMatchSummary], int]:
        """The matches the player has a stats row for, newest first."""
        stmt = self._matches().where(col(PlayerMatchStats.player_id) == player_id)
        count_stmt = (
            select(func.count())
            .select_from(PlayerMatchStats)
            .where(col(PlayerMatchStats.player_id) == player_id)
        )
        if competition_season_id is not None:
            stmt = stmt.where(
                col(PlayerMatchStats.competition_season_id) == competition_season_id
            )
            count_stmt = count_stmt.where(
                col(PlayerMatchStats.competition_season_id) == competition_season_id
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
        self, player_id: uuid.UUID, match_id: uuid.UUID
    ) -> tuple[PlayerMatchStats, PlayerMatchSummary] | None:
        row = self.session.execute(
            self._matches().where(
                col(PlayerMatchStats.player_id) == player_id,
                col(PlayerMatchStats.match_id) == match_id,
            )
        ).first()
        return None if row is None else (row[0], _summary(row))

    def match_counts(
        self, player_id: uuid.UUID, match_id: uuid.UUID
    ) -> list[tuple[str, str, str, int]]:
        rows = self.session.exec(
            select(PlayerMatchEventCount)
            .where(
                col(PlayerMatchEventCount.player_id) == player_id,
                col(PlayerMatchEventCount.match_id) == match_id,
            )
            .order_by(
                col(PlayerMatchEventCount.count).desc(),
                col(PlayerMatchEventCount.type_name),
                col(PlayerMatchEventCount.qualifier),
                col(PlayerMatchEventCount.value),
            )
        ).all()
        return [(row.type_name, row.qualifier, row.value, row.count) for row in rows]

    # ── Clean layer ──────────────────────────────────────────────────────────

    def lineup(self, player_id: uuid.UUID, match_id: uuid.UUID) -> Lineup | None:
        return self.session.exec(
            select(Lineup).where(
                col(Lineup.player_id) == player_id, col(Lineup.match_id) == match_id
            )
        ).first()

    def stints(self, lineup_id: uuid.UUID) -> list[PlayerStint]:
        rows = self.session.exec(
            select(LineupPosition, Position.name)
            .join(Position, col(Position.id) == col(LineupPosition.position_id))
            .where(col(LineupPosition.lineup_id) == lineup_id)
            .order_by(
                col(LineupPosition.from_period),
                col(LineupPosition.from_seconds),
                col(LineupPosition.to_seconds),
            )
        ).all()
        return [
            PlayerStint(
                position=position,
                **stint.model_dump(
                    include={
                        "from_period",
                        "to_period",
                        "from_seconds",
                        "to_seconds",
                        "start_reason",
                        "end_reason",
                    }
                ),
            )
            for stint, position in rows
        ]

    def _matches(self) -> Any:
        """Stats rows joined to their match, competition, season and teams."""
        team = cast(Any, aliased(Team))
        opponent = cast(Any, aliased(Team))
        is_home = col(PlayerMatchStats.team_id) == col(SoccerMatch.home_team_id)
        # SQLAlchemy's select: sqlmodel's is typed for at most four columns.
        return (
            sa_select(
                PlayerMatchStats,
                SoccerMatch,
                col(Competition.name),
                col(Season.name),
                team.name,
                opponent.id,
                opponent.name,
            )
            .join(SoccerMatch, col(SoccerMatch.id) == col(PlayerMatchStats.match_id))
            .join(
                CompetitionSeason,
                col(CompetitionSeason.id)
                == col(PlayerMatchStats.competition_season_id),
            )
            .join(
                Competition,
                col(Competition.id) == col(CompetitionSeason.competition_id),
            )
            .join(Season, col(Season.id) == col(CompetitionSeason.season_id))
            .join(team, team.id == col(PlayerMatchStats.team_id))
            .join(
                opponent,
                opponent.id
                == case(
                    (is_home, col(SoccerMatch.away_team_id)),
                    else_=col(SoccerMatch.home_team_id),
                ),
            )
        )


def _summary(row: Any) -> PlayerMatchSummary:
    stats, match, competition, season, team, opponent_id, opponent = row
    is_home = stats.team_id == match.home_team_id
    return PlayerMatchSummary(
        match_id=match.id,
        match_date=match.match_date,
        competition_season_id=stats.competition_season_id,
        competition_name=competition,
        season_name=season,
        team_id=stats.team_id,
        team_name=team,
        opponent_id=opponent_id,
        opponent_name=opponent,
        is_home=is_home,
        team_score=match.home_score if is_home else match.away_score,
        opponent_score=match.away_score if is_home else match.home_score,
        started=stats.started,
        minutes_played=round(stats.minutes_played, 2),
        xg=round(stats.xg, 2),
    )
