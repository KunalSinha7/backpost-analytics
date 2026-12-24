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
from app.api.repositories.stat_group import StatGroupRepository
from app.api.services.event_counts import (
    DECIMAL,
    RATED,
    Layout,
    by_type,
    in_sections,
    key_stats,
    with_values,
)
from app.api.sorting import PlayerSort, SortOrder
from app.core.key_stats import CountRow
from app.core.models.event import EventPublic
from app.core.models.player import Player, PlayerPublic
from app.core.models.player_stats import (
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


def _per_90(value: float, minutes: float) -> float:
    return round(value * 90.0 / minutes, 2) if minutes > 0 else 0.0


def _totals(
    appearances: int,
    minutes: float,
    xg: float,
    counts: list[CountRow],
    stored: Mapping[str, int],
    layout: Layout,
) -> PlayerStatsTotals:
    def per_match(total: float) -> float:
        return round(total / appearances, 2) if appearances else 0.0

    def line(row: CountRow, breakdown: Sequence[CountRow] = ()) -> PlayerStatTotal:
        type_name, qualifier, value, total = row
        return PlayerStatTotal(
            type_name=type_name,
            qualifier=qualifier,
            value=value,
            total=total,
            per_90=_per_90(total, minutes),
            per_match=per_match(total),
            breakdown=[line(r) for r in breakdown],
        )

    return PlayerStatsTotals(
        appearances=appearances,
        minutes_played=round(minutes, 2),
        xg=round(xg, 2),
        xg_per_90=_per_90(xg, minutes),
        xg_per_match=per_match(xg),
        key_stats=[
            PlayerKeyStat(
                name=name,
                group=group,
                rated=name in RATED,
                decimal=name in DECIMAL,
                total=round(total, 2),
                per_90=_per_90(total, minutes),
                per_match=per_match(total),
                pct=pct,
            )
            for name, group, total, pct in in_sections(
                with_values(key_stats(stored), {"xG": xg}), layout
            )
        ],
        stats=[line(row, breakdown) for row, breakdown in by_type(counts)],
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
        stored = self.repo.season_key_stats(player_id)
        career = self.repo.career_stats(player_id)
        layout = StatGroupRepository(self.session).layout()
        return PlayerStatsPublic(
            player_id=player.id,
            player_name=player.name,
            seasons=[
                PlayerCompetitionSeasonStatsPublic(
                    competition_season_id=row.competition_season_id,
                    competition_name=competition,
                    season_name=season,
                    **_totals(
                        row.appearances,
                        row.minutes_played,
                        row.xg,
                        counts.get(row.competition_season_id, []),
                        stored.get(row.competition_season_id, {}),
                        layout,
                    ).model_dump(),
                )
                for row, competition, season in self.repo.season_stats(player_id)
            ],
            career=(
                _totals(
                    career.appearances,
                    career.minutes_played,
                    career.xg,
                    self.repo.career_counts(player_id),
                    self.repo.career_key_stats(player_id),
                    layout,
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
        return PlayerMatchPublic(
            **summary.model_dump(),
            player_id=player.id,
            player_name=player.name,
            jersey_number=stats.jersey_number,
            appeared=stats.appeared,
            stints=self.repo.stints(lineup.id),
            events=[EventPublic.from_row(event, names) for event in events],
            key_stats=[
                PlayerMatchKeyStat(
                    name=name,
                    group=group,
                    rated=name in RATED,
                    decimal=name in DECIMAL,
                    count=round(count, 2),
                    per_90=_per_90(count, stats.minutes_played),
                    pct=pct,
                )
                for name, group, count, pct in in_sections(
                    with_values(
                        key_stats(self.repo.match_key_stats(player_id, match_id)),
                        {"xG": stats.xg},
                    ),
                    StatGroupRepository(self.session).layout(),
                )
            ],
            stats=[
                _match_line(row, stats.minutes_played, breakdown)
                for row, breakdown in by_type(counts)
            ],
        )
