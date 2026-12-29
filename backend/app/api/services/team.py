import uuid
from collections.abc import Mapping, Sequence

from sqlmodel import Session

from app.api.exceptions.team import (
    MatchNotFoundError,
    MatchStatsNotBuiltError,
    TeamNotFoundError,
    TeamNotInMatchError,
)
from app.api.repositories.stat_catalog import StatCatalogRepository
from app.api.repositories.team import TeamRepository
from app.api.services.event_counts import by_type
from app.api.services.stat_assembly import Layout, assemble_stats
from app.core.event_fields import CountRow
from app.core.models.stat_definition import StatDefinition
from app.core.models.team import Team
from app.core.models.team_stats import (
    TeamCompetitionSeasonStatsPublic,
    TeamKeyStat,
    TeamMatchesPublic,
    TeamMatchKeyStat,
    TeamMatchPublic,
    TeamStatLine,
    TeamStatsPublic,
    TeamStatsTotals,
    TeamStatTotal,
    TeamTotalsBase,
)


def _per_match(total: float, matches: int) -> float:
    return round(total / matches, 2) if matches else 0.0


def _totals(
    row: TeamTotalsBase,
    counts: list[CountRow],
    stored_values: Mapping[str, float],
    definitions: Sequence[StatDefinition],
    layout: Layout,
) -> TeamStatsTotals:
    played = row.matches_played

    def line(count: CountRow, breakdown: Sequence[CountRow] = ()) -> TeamStatTotal:
        type_name, qualifier, value, total = count
        return TeamStatTotal(
            type_name=type_name,
            qualifier=qualifier,
            value=value,
            total=total,
            per_match=_per_match(total, played),
            breakdown=[line(r) for r in breakdown],
        )

    assembled = assemble_stats(
        definitions,
        layout,
        stored_values,
        {
            "xg": row.xg_for,
            "xga": row.xg_against,
            "clean_sheets": float(row.clean_sheets),
            "goals_conceded": float(row.goals_against),
            "xg_faced": row.xg_against,
        },
        team=True,
        keeper=True,
    )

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
        key_stats=[
            TeamKeyStat(
                name=stat.name,
                group=stat.group,
                rated=stat.rated,
                decimal=stat.decimal,
                total=round(stat.total, 2),
                per_match=(
                    round(stat.total, 2)
                    if stat.ratio
                    else _per_match(stat.total, played)
                ),
                pct=stat.pct,
            )
            for stat in assembled
        ],
        stats=[line(count, breakdown) for count, breakdown in by_type(counts)],
    )


def _match_line(row: CountRow, breakdown: Sequence[CountRow] = ()) -> TeamStatLine:
    type_name, qualifier, value, count = row
    return TeamStatLine(
        type_name=type_name,
        qualifier=qualifier,
        value=value,
        count=count,
        breakdown=[_match_line(r) for r in breakdown],
    )


class TeamService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = TeamRepository(session)

    def get_team(self, team_id: uuid.UUID) -> Team | None:
        return self.repo.get_by_id(team_id)

    def get_stats(self, team_id: uuid.UUID) -> TeamStatsPublic | None:
        """Season and career rows, as the rollup jobs left them."""
        team = self.repo.get_by_id(team_id)
        if team is None:
            return None
        counts = self.repo.season_counts(team_id)
        stored = self.repo.season_stat_values(team_id)
        career = self.repo.career_stats(team_id)
        catalog = StatCatalogRepository(self.session)
        definitions = catalog.definitions()
        layout = catalog.layout()
        return TeamStatsPublic(
            team_id=team.id,
            team_name=team.name,
            seasons=[
                TeamCompetitionSeasonStatsPublic(
                    competition_season_id=row.competition_season_id,
                    competition_name=competition,
                    season_name=season,
                    **_totals(
                        row,
                        counts.get(row.competition_season_id, []),
                        stored.get(row.competition_season_id, {}),
                        definitions,
                        layout,
                    ).model_dump(),
                )
                for row, competition, season in self.repo.season_stats(team_id)
            ],
            career=(
                _totals(
                    career,
                    self.repo.career_counts(team_id),
                    self.repo.career_stat_values(team_id),
                    definitions,
                    layout,
                )
                if career
                else None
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
        counts = self.repo.match_counts(team_id, match_id)
        catalog = StatCatalogRepository(self.session)
        assembled = assemble_stats(
            catalog.definitions(),
            catalog.layout(),
            self.repo.match_stat_values(team_id, match_id),
            {
                "xg": summary.xg_for,
                "xga": summary.xg_against,
                "clean_sheets": float(int(summary.goals_against == 0)),
                "goals_conceded": float(summary.goals_against or 0),
                "xg_faced": summary.xg_against,
            },
            team=True,
            keeper=True,
        )
        return TeamMatchPublic(
            **summary.model_dump(),
            key_stats=[
                TeamMatchKeyStat(
                    name=stat.name,
                    group=stat.group,
                    rated=stat.rated,
                    decimal=stat.decimal,
                    count=round(stat.total, 2),
                    pct=stat.pct,
                )
                for stat in assembled
            ],
            stats=[_match_line(row, breakdown) for row, breakdown in by_type(counts)],
        )
