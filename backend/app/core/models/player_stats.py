"""Calculated layer for players (#131, #125, #126): per-match rows, and their
sums per competition season and per career. Written only by the `stats`
module; see "Change propagation" in docs/data-architecture.md.

Event counts live in child tables, so a rollup is a plain SUM … GROUP BY.
Each row counts one event type (`qualifier` and `value` empty), or the events
of that type with one qualifier value, such as Pass / pass_outcome /
Incomplete or Pass / pass_cross / true (#166). The qualifiers counted are the
stats module's `QUALIFIERS` and `FLAGS`. Children cascade with their parent
row. Every other foreign key is RESTRICT: deleting a player, match, team or
competition season must go through the stats jobs, which roll the change up,
instead of silently dropping per-match rows that season and career rows still
count.
"""

import uuid

from sqlalchemy import ForeignKeyConstraint, Index
from sqlmodel import Field, SQLModel

from app.core.models.event import EventPublic


class PlayerMatchStats(SQLModel, table=True):
    """One player in one match's lineup, unused substitutes included."""

    __tablename__ = "player_match_stats"
    __table_args__ = (
        # Rollups sum one player's rows in one competition season.
        Index(
            "ix_player_match_stats_player_competition_season",
            "player_id",
            "competition_season_id",
        ),
    )
    player_id: uuid.UUID = Field(foreign_key="player.id", primary_key=True)
    # Indexed: the stats job reads and replaces one match's rows.
    match_id: uuid.UUID = Field(
        foreign_key="soccer_match.id", primary_key=True, index=True
    )
    # The match's, copied so a match moved to another competition season can
    # still roll up the season it left.
    competition_season_id: uuid.UUID = Field(
        foreign_key="competition_season.id", index=True
    )
    team_id: uuid.UUID = Field(foreign_key="team.id", index=True)
    started: bool
    jersey_number: int
    # At least one stint, even a 0-second one. Unused substitutes have none.
    appeared: bool
    # The union of the stints, unrounded.
    minutes_played: float
    # StatsBomb xG of the player's shots, penalty shootout kicks excluded.
    xg: float = Field(sa_column_kwargs={"server_default": "0"})
    # The union of the player's stints at Goalkeeper, unrounded.
    minutes_in_goal: float = Field(default=0, sa_column_kwargs={"server_default": "0"})
    # Goals the opponent scored while the player was in goal, own goals by the
    # player's team included.
    goals_conceded: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    # At least 60 minutes in goal, conceding none of them.
    clean_sheet: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    # StatsBomb xG of the opponent's shots while the player was in goal.
    xg_faced: float = Field(default=0, sa_column_kwargs={"server_default": "0"})


class PlayerMatchEventCount(SQLModel, table=True):
    __tablename__ = "player_match_event_count"
    __table_args__ = (
        ForeignKeyConstraint(
            ["player_id", "match_id"],
            ["player_match_stats.player_id", "player_match_stats.match_id"],
            ondelete="CASCADE",
        ),
    )
    player_id: uuid.UUID = Field(primary_key=True)
    match_id: uuid.UUID = Field(primary_key=True)
    type_name: str = Field(max_length=100, primary_key=True)
    qualifier: str = Field(
        default="",
        max_length=50,
        primary_key=True,
        sa_column_kwargs={"server_default": ""},
    )
    value: str = Field(
        default="",
        max_length=50,
        primary_key=True,
        sa_column_kwargs={"server_default": ""},
    )
    count: int


class PlayerCompetitionSeasonStats(SQLModel, table=True):
    """Sums of a player's per-match rows in one competition season."""

    __tablename__ = "player_competition_season_stats"
    player_id: uuid.UUID = Field(foreign_key="player.id", primary_key=True)
    competition_season_id: uuid.UUID = Field(
        foreign_key="competition_season.id", primary_key=True, index=True
    )
    appearances: int
    minutes_played: float
    xg: float = Field(sa_column_kwargs={"server_default": "0"})
    minutes_in_goal: float = Field(default=0, sa_column_kwargs={"server_default": "0"})
    goals_conceded: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    clean_sheets: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    xg_faced: float = Field(default=0, sa_column_kwargs={"server_default": "0"})


class PlayerCompetitionSeasonEventCount(SQLModel, table=True):
    __tablename__ = "player_competition_season_event_count"
    __table_args__ = (
        ForeignKeyConstraint(
            ["player_id", "competition_season_id"],
            [
                "player_competition_season_stats.player_id",
                "player_competition_season_stats.competition_season_id",
            ],
            ondelete="CASCADE",
        ),
    )
    player_id: uuid.UUID = Field(primary_key=True)
    competition_season_id: uuid.UUID = Field(primary_key=True)
    type_name: str = Field(max_length=100, primary_key=True)
    qualifier: str = Field(
        default="",
        max_length=50,
        primary_key=True,
        sa_column_kwargs={"server_default": ""},
    )
    value: str = Field(
        default="",
        max_length=50,
        primary_key=True,
        sa_column_kwargs={"server_default": ""},
    )
    count: int


class PlayerCareerStats(SQLModel, table=True):
    """Sums of a player's competition season rows."""

    __tablename__ = "player_career_stats"
    player_id: uuid.UUID = Field(foreign_key="player.id", primary_key=True)
    appearances: int
    minutes_played: float
    xg: float = Field(sa_column_kwargs={"server_default": "0"})
    minutes_in_goal: float = Field(default=0, sa_column_kwargs={"server_default": "0"})
    goals_conceded: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    clean_sheets: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    xg_faced: float = Field(default=0, sa_column_kwargs={"server_default": "0"})


class PlayerCareerEventCount(SQLModel, table=True):
    __tablename__ = "player_career_event_count"
    player_id: uuid.UUID = Field(
        foreign_key="player_career_stats.player_id",
        primary_key=True,
        ondelete="CASCADE",
    )
    type_name: str = Field(max_length=100, primary_key=True)
    qualifier: str = Field(
        default="",
        max_length=50,
        primary_key=True,
        sa_column_kwargs={"server_default": ""},
    )
    value: str = Field(
        default="",
        max_length=50,
        primary_key=True,
        sa_column_kwargs={"server_default": ""},
    )
    count: int


# ── API schemas ─────────────────────────────────────────────────────────────


class PlayerStatTotal(SQLModel):
    """One event type over a season or a career, or one qualifier value of
    it (in its `breakdown`)."""

    type_name: str
    # Empty on the type's row. Else the event column, such as pass_outcome,
    # and its value ('true' for a flag such as pass_cross).
    qualifier: str
    value: str
    total: int
    # total × 90 / minutes, 0 when minutes are 0.
    per_90: float
    # total ÷ appearances, 0 when appearances are 0.
    per_match: float
    # The type's qualifier values, by qualifier then most frequent first.
    breakdown: list["PlayerStatTotal"]


class PlayerKeyStat(SQLModel):
    """A named stat derived from the event counts, such as passes completed."""

    name: str
    # Its page section (stat_group); "Other" when it has none. Key stats come
    # ordered by section, then by their position in it.
    group: str
    # Has a percentage, though pct is null when its base is 0.
    rated: bool
    # A decimal, such as xG, shown to 2 places even when whole.
    decimal: bool
    # A count, or xG.
    total: float
    per_90: float
    per_match: float
    # total as a percentage of a related stat (passes completed of passes);
    # None when there's none, or it's 0.
    pct: float | None


class PlayerStatsTotals(SQLModel):
    appearances: int
    minutes_played: float
    xg: float
    # xg × 90 / minutes, 0 when minutes are 0.
    xg_per_90: float
    # xg ÷ appearances, 0 when appearances are 0.
    xg_per_match: float
    # Minutes at Goalkeeper. A player with none in their career gets no
    # Goalkeeping key stats.
    minutes_in_goal: float
    key_stats: list[PlayerKeyStat]
    stats: list[PlayerStatTotal]


class PlayerCompetitionSeasonStatsPublic(PlayerStatsTotals):
    competition_season_id: uuid.UUID
    competition_name: str
    season_name: str


class PlayerStatsPublic(SQLModel):
    """A player's stats per competition season (newest first) and career."""

    player_id: uuid.UUID
    player_name: str
    seasons: list[PlayerCompetitionSeasonStatsPublic]
    # None until the player's career rollup has run.
    career: PlayerStatsTotals | None


class PlayerStatLine(SQLModel):
    """One event type in one match, or one qualifier value of it."""

    type_name: str
    qualifier: str
    value: str
    count: int
    # count × 90 / minutes, 0 when minutes are 0.
    per_90: float
    breakdown: list["PlayerStatLine"]


class PlayerMatchKeyStat(SQLModel):
    name: str
    # Its page section (stat_group); "Other" when it has none. Key stats come
    # ordered by section, then by their position in it.
    group: str
    # Has a percentage, though pct is null when its base is 0.
    rated: bool
    # A decimal, such as xG, shown to 2 places even when whole.
    decimal: bool
    # A count, or xG.
    count: float
    per_90: float
    pct: float | None


class PlayerMatchSummary(SQLModel):
    """A match a player is in the lineup for, from their team's side."""

    match_id: uuid.UUID
    match_date: str
    competition_season_id: uuid.UUID
    competition_name: str
    season_name: str
    team_id: uuid.UUID
    team_name: str
    opponent_id: uuid.UUID
    opponent_name: str
    is_home: bool
    team_score: int | None
    opponent_score: int | None
    started: bool
    minutes_played: float
    xg: float


class PlayerMatchesPublic(SQLModel):
    data: list[PlayerMatchSummary]
    count: int


class PlayerStint(SQLModel):
    position: str
    from_period: int
    to_period: int
    from_seconds: int
    to_seconds: int
    start_reason: str
    end_reason: str


class PlayerMatchPublic(PlayerMatchSummary):
    """Everything one player did in one match."""

    player_id: uuid.UUID
    # Minutes at Goalkeeper; with none, no Goalkeeping key stats.
    minutes_in_goal: float
    player_name: str
    jersey_number: int
    appeared: bool
    stints: list[PlayerStint]
    # The player's events, in match order.
    events: list[EventPublic]
    key_stats: list[PlayerMatchKeyStat]
    stats: list[PlayerStatLine]


# A key stat's total (core.key_stats), stored by the stats job so the API
# reads it rather than deriving it. Only non-zero totals have a row.
class PlayerMatchKeyStatValue(SQLModel, table=True):
    __tablename__ = "player_match_key_stat"
    __table_args__ = (
        ForeignKeyConstraint(
            ["player_id", "match_id"],
            ["player_match_stats.player_id", "player_match_stats.match_id"],
            ondelete="CASCADE",
        ),
    )
    player_id: uuid.UUID = Field(primary_key=True)
    match_id: uuid.UUID = Field(primary_key=True)
    name: str = Field(max_length=100, primary_key=True)
    total: int


class PlayerCompetitionSeasonKeyStatValue(SQLModel, table=True):
    __tablename__ = "player_competition_season_key_stat"
    __table_args__ = (
        ForeignKeyConstraint(
            ["player_id", "competition_season_id"],
            [
                "player_competition_season_stats.player_id",
                "player_competition_season_stats.competition_season_id",
            ],
            ondelete="CASCADE",
        ),
    )
    player_id: uuid.UUID = Field(primary_key=True)
    competition_season_id: uuid.UUID = Field(primary_key=True)
    name: str = Field(max_length=100, primary_key=True)
    total: int


class PlayerCareerKeyStatValue(SQLModel, table=True):
    __tablename__ = "player_career_key_stat"
    player_id: uuid.UUID = Field(
        foreign_key="player_career_stats.player_id",
        primary_key=True,
        ondelete="CASCADE",
    )
    name: str = Field(max_length=100, primary_key=True)
    total: int


class PlayerMatchMetric(SQLModel, table=True):
    __tablename__ = "player_match_metric"
    __table_args__ = (
        ForeignKeyConstraint(
            ["player_id", "match_id"],
            ["player_match_stats.player_id", "player_match_stats.match_id"],
            ondelete="CASCADE",
        ),
    )
    player_id: uuid.UUID = Field(primary_key=True)
    match_id: uuid.UUID = Field(primary_key=True)
    name: str = Field(max_length=100, primary_key=True)
    total: float


class PlayerCompetitionSeasonMetric(SQLModel, table=True):
    __tablename__ = "player_competition_season_metric"
    __table_args__ = (
        ForeignKeyConstraint(
            ["player_id", "competition_season_id"],
            [
                "player_competition_season_stats.player_id",
                "player_competition_season_stats.competition_season_id",
            ],
            ondelete="CASCADE",
        ),
    )
    player_id: uuid.UUID = Field(primary_key=True)
    competition_season_id: uuid.UUID = Field(primary_key=True)
    name: str = Field(max_length=100, primary_key=True)
    total: float


class PlayerCareerMetric(SQLModel, table=True):
    __tablename__ = "player_career_metric"
    player_id: uuid.UUID = Field(
        foreign_key="player_career_stats.player_id",
        primary_key=True,
        ondelete="CASCADE",
    )
    name: str = Field(max_length=100, primary_key=True)
    total: float
