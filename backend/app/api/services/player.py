import uuid
from collections.abc import Mapping, Sequence

from sqlmodel import Session

from app.api.exceptions.player import (
    MatchNotFoundError,
    MatchStatsNotBuiltError,
    NotInLineupError,
    PlayerNotFoundError,
)
from app.api.repositories.event import EventRepository
from app.api.repositories.player import PlayerRepository
from app.api.repositories.stat_catalog import StatCatalogRepository
from app.api.services.event_counts import by_type
from app.api.services.stat_assembly import Layout, assemble_stats
from app.api.sorting import PlayerSort, SortOrder
from app.core.event_fields import CountRow
from app.core.models.event import EventPublic
from app.core.models.player import Player, PlayerPublic
from app.core.models.player_stats import (
    PlayerCareerStats,
    PlayerCompetitionSeasonStats,
    PlayerCompetitionSeasonStatsPublic,
    PlayerKeyStat,
    PlayerMatchesPublic,
    PlayerMatchKeyStat,
    PlayerMatchPublic,
    PlayerStatLine,
    PlayerStatsPublic,
    PlayerStatsTotals,
    PlayerStatTotal,
)
from app.core.models.stat_definition import StatDefinition


def _per_90(value: float, minutes: float) -> float:
    return round(value * 90.0 / minutes, 2) if minutes > 0 else 0.0


def _totals(
    row: PlayerCompetitionSeasonStats | PlayerCareerStats,
    counts: list[CountRow],
    stored_values: Mapping[str, float],
    definitions: Sequence[StatDefinition],
    layout: Layout,
    *,
    keeper: bool,
) -> PlayerStatsTotals:
    appearances, minutes, xg = row.appearances, row.minutes_played, row.xg

    def per_match(total: float) -> float:
        return round(total / appearances, 2) if appearances else 0.0

    def line(
        count_row: CountRow, breakdown: Sequence[CountRow] = ()
    ) -> PlayerStatTotal:
        type_name, qualifier, value, total = count_row
        return PlayerStatTotal(
            type_name=type_name,
            qualifier=qualifier,
            value=value,
            total=total,
            per_90=_per_90(total, minutes),
            per_match=per_match(total),
            breakdown=[line(r) for r in breakdown],
        )

    column_values = {
        "xg": xg,
        "clean_sheets": float(row.clean_sheets),
        "goals_conceded": float(row.goals_conceded),
        "xg_faced": row.xg_faced,
    }
    assembled = assemble_stats(
        definitions,
        layout,
        stored_values,
        column_values,
        team=False,
        keeper=keeper,
    )

    return PlayerStatsTotals(
        appearances=appearances,
        minutes_played=round(minutes, 2),
        xg=round(xg, 2),
        xg_per_90=_per_90(xg, minutes),
        xg_per_match=per_match(xg),
        minutes_in_goal=round(row.minutes_in_goal, 2),
        key_stats=[
            PlayerKeyStat(
                name=stat.name,
                group=stat.group,
                rated=stat.rated,
                decimal=stat.decimal,
                total=round(stat.total, 2),
                per_90=(
                    round(stat.total, 2)
                    if stat.ratio
                    else _per_90(
                        stat.total,
                        row.minutes_in_goal if stat.keeper_only else minutes,
                    )
                ),
                per_match=round(stat.total, 2) if stat.ratio else per_match(stat.total),
                pct=stat.pct,
            )
            for stat in assembled
        ],
        stats=[line(count_row, breakdown) for count_row, breakdown in by_type(counts)],
    )


def _match_line(
    row: CountRow, minutes: float, breakdown: Sequence[CountRow] = ()
) -> PlayerStatLine:
    type_name, qualifier, value, count = row
    return PlayerStatLine(
        type_name=type_name,
        qualifier=qualifier,
        value=value,
        count=count,
        per_90=_per_90(count, minutes),
        breakdown=[_match_line(r, minutes) for r in breakdown],
    )


class PlayerService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = PlayerRepository(session)

    def list_players(
        self,
        skip: int = 0,
        limit: int = 100,
        name_search: str | None = None,
        sort: PlayerSort | None = None,
        order: SortOrder | None = None,
    ) -> tuple[list[tuple[Player, int]], int]:
        return self.repo.list_all(
            skip=skip, limit=limit, name_search=name_search, sort=sort, order=order
        )

    def get_player(self, player_id: uuid.UUID) -> PlayerPublic | None:
        player = self.repo.get_by_id(player_id)
        if player is None:
            return None
        return PlayerPublic.model_validate(player).model_copy(
            update={"match_count": self.repo.match_count(player_id)}
        )

    def get_stats(self, player_id: uuid.UUID) -> PlayerStatsPublic | None:
        """Season and career rows, as the rollup jobs left them."""
        player = self.repo.get_by_id(player_id)
        if player is None:
            return None
        counts = self.repo.season_counts(player_id)
        stored = self.repo.season_stat_values(player_id)
        career = self.repo.career_stats(player_id)
        catalog = StatCatalogRepository(self.session)
        definitions = catalog.definitions()
        layout = catalog.layout()
        keeper = career is not None and career.minutes_in_goal > 0
        return PlayerStatsPublic(
            player_id=player.id,
            player_name=player.name,
            seasons=[
                PlayerCompetitionSeasonStatsPublic(
                    competition_season_id=row.competition_season_id,
                    competition_name=competition,
                    season_name=season,
                    **_totals(
                        row,
                        counts.get(row.competition_season_id, []),
                        stored.get(row.competition_season_id, {}),
                        definitions,
                        layout,
                        keeper=keeper,
                    ).model_dump(),
                )
                for row, competition, season in self.repo.season_stats(player_id)
            ],
            career=(
                _totals(
                    career,
                    self.repo.career_counts(player_id),
                    self.repo.career_stat_values(player_id),
                    definitions,
                    layout,
                    keeper=keeper,
                )
                if career
                else None
            ),
        )

    def list_matches(
        self,
        player_id: uuid.UUID,
        competition_season_id: uuid.UUID | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> PlayerMatchesPublic | None:
        if self.repo.get_by_id(player_id) is None:
            return None
        data, count = self.repo.list_matches(
            player_id, competition_season_id, skip=skip, limit=limit
        )
        return PlayerMatchesPublic(data=data, count=count)

    def get_match(self, player_id: uuid.UUID, match_id: uuid.UUID) -> PlayerMatchPublic:
        """Match context, stints and events from the clean layer; minutes and
        counts from player_match_stats."""
        player = self.repo.get_by_id(player_id)
        if player is None:
            raise PlayerNotFoundError
        if self.repo.get_match(match_id) is None:
            raise MatchNotFoundError
        lineup = self.repo.lineup(player_id, match_id)
        if lineup is None:
            raise NotInLineupError
        found = self.repo.match_summary(player_id, match_id)
        if found is None:
            raise MatchStatsNotBuiltError
        stats, summary = found
        counts = self.repo.match_counts(player_id, match_id)
        events, names = EventRepository(self.session).list_by_player_in_match(
            player_id, match_id
        )
        catalog = StatCatalogRepository(self.session)
        assembled = assemble_stats(
            catalog.definitions(),
            catalog.layout(),
            self.repo.match_stat_values(player_id, match_id),
            {
                "xg": stats.xg,
                "clean_sheets": float(int(stats.clean_sheet)),
                "goals_conceded": float(stats.goals_conceded),
                "xg_faced": stats.xg_faced,
            },
            team=False,
            keeper=stats.minutes_in_goal > 0,
        )
        return PlayerMatchPublic(
            **summary.model_dump(),
            player_id=player.id,
            player_name=player.name,
            jersey_number=stats.jersey_number,
            appeared=stats.appeared,
            minutes_in_goal=round(stats.minutes_in_goal, 2),
            stints=self.repo.stints(lineup.id),
            events=[EventPublic.from_row(event, names) for event in events],
            key_stats=[
                PlayerMatchKeyStat(
                    name=stat.name,
                    group=stat.group,
                    rated=stat.rated,
                    decimal=stat.decimal,
                    count=round(stat.total, 2),
                    per_90=(
                        round(stat.total, 2)
                        if stat.ratio
                        else _per_90(
                            stat.total,
                            stats.minutes_in_goal
                            if stat.keeper_only
                            else stats.minutes_played,
                        )
                    ),
                    pct=stat.pct,
                )
                for stat in assembled
            ],
            stats=[
                _match_line(row, stats.minutes_played, breakdown)
                for row, breakdown in by_type(counts)
            ],
        )
