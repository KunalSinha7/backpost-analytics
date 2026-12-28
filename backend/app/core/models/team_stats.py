"""Calculated layer for teams (#132): per-match rows, and their sums per
competition season and per career. Written only by the `stats` module, like
the player tables (core.models.player_stats), with the same foreign keys and
the same event-count key (type, qualifier, value): event-count children
cascade with their parent row, every other key is RESTRICT.

Goals are the match score, which StatsBomb records without penalty shootout
goals, so a match decided by a shootout is a draw.
"""

import uuid

from sqlalchemy import ForeignKeyConstraint, Index
from sqlmodel import Field, SQLModel


class TeamMatchStats(SQLModel, table=True):
    """One team in one match, home or away."""

    __tablename__ = "team_match_stats"
    __table_args__ = (
        # Rollups sum one team's rows in one competition season.
        Index(
            "ix_team_match_stats_team_competition_season",
            "team_id",
            "competition_season_id",
        ),
    )
    team_id: uuid.UUID = Field(foreign_key="team.id", primary_key=True)
    # Indexed: the stats job reads and replaces one match's rows.
    match_id: uuid.UUID = Field(
        foreign_key="soccer_match.id", primary_key=True, index=True
    )
    # The match's, copied so a match moved to another competition season can
    # still roll up the season it left.
    competition_season_id: uuid.UUID = Field(
        foreign_key="competition_season.id", index=True
    )
    opponent_id: uuid.UUID = Field(foreign_key="team.id", index=True)
    is_home: bool
    # None when the match has no score.
    goals_for: int | None = None
    goals_against: int | None = None
    # "W", "D" or "L" from the score; None without one.
    result: str | None = Field(default=None, max_length=1)
    # StatsBomb xG of the team's shots and of the opponent's, penalty shootout
    # kicks excluded. Shots by players not in a lineup count.
    xg_for: float = Field(sa_column_kwargs={"server_default": "0"})
    xg_against: float = Field(sa_column_kwargs={"server_default": "0"})
    # The opponent scored no goals, own goals included; False without a score.
    clean_sheet: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )


class TeamMatchEventCount(SQLModel, table=True):
    __tablename__ = "team_match_event_count"
    __table_args__ = (
        ForeignKeyConstraint(
            ["team_id", "match_id"],
            ["team_match_stats.team_id", "team_match_stats.match_id"],
            ondelete="CASCADE",
        ),
    )
    team_id: uuid.UUID = Field(primary_key=True)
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


class TeamTotalsBase(SQLModel):
    """Sums of match rows. Matches without a score count as played, add no
    goals and have no result."""

    matches_played: int
    wins: int
    draws: int
    losses: int
    goals_for: int
    goals_against: int
    xg_for: float = Field(sa_column_kwargs={"server_default": "0"})
    xg_against: float = Field(sa_column_kwargs={"server_default": "0"})
    clean_sheets: int = Field(default=0, sa_column_kwargs={"server_default": "0"})


class TeamCompetitionSeasonStats(TeamTotalsBase, table=True):
    """Sums of a team's per-match rows in one competition season."""

    __tablename__ = "team_competition_season_stats"
    team_id: uuid.UUID = Field(foreign_key="team.id", primary_key=True)
    competition_season_id: uuid.UUID = Field(
        foreign_key="competition_season.id", primary_key=True, index=True
    )


class TeamCompetitionSeasonEventCount(SQLModel, table=True):
    __tablename__ = "team_competition_season_event_count"
    __table_args__ = (
        ForeignKeyConstraint(
            ["team_id", "competition_season_id"],
            [
                "team_competition_season_stats.team_id",
                "team_competition_season_stats.competition_season_id",
            ],
            ondelete="CASCADE",
        ),
    )
    team_id: uuid.UUID = Field(primary_key=True)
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


class TeamCareerStats(TeamTotalsBase, table=True):
    """Sums of a team's competition season rows."""

    __tablename__ = "team_career_stats"
    team_id: uuid.UUID = Field(foreign_key="team.id", primary_key=True)


class TeamCareerEventCount(SQLModel, table=True):
    __tablename__ = "team_career_event_count"
    team_id: uuid.UUID = Field(
        foreign_key="team_career_stats.team_id",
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


class TeamStatTotal(SQLModel):
    """One event type over a season or a career, or one qualifier value of
    it (in its `breakdown`). See PlayerStatTotal."""

    type_name: str
    qualifier: str
    value: str
    total: int
    # total ÷ matches played, 0 when none.
    per_match: float
    breakdown: list["TeamStatTotal"]


class TeamKeyStat(SQLModel):
    """A named stat derived from the event counts. See PlayerKeyStat."""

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
    per_match: float
    pct: float | None


class TeamStatsTotals(TeamTotalsBase):
    # goals ÷ matches played, 0 when none.
    goals_for_per_match: float
    goals_against_per_match: float
    # xG ÷ matches played, 0 when none.
    xg_for_per_match: float
    xg_against_per_match: float
    key_stats: list[TeamKeyStat]
    stats: list[TeamStatTotal]


class TeamCompetitionSeasonStatsPublic(TeamStatsTotals):
    competition_season_id: uuid.UUID
    competition_name: str
    season_name: str


class TeamStatsPublic(SQLModel):
    """A team's stats per competition season (newest first) and career."""

    team_id: uuid.UUID
    team_name: str
    seasons: list[TeamCompetitionSeasonStatsPublic]
    # None until the team's career rollup has run.
    career: TeamStatsTotals | None


class TeamStatLine(SQLModel):
    """One event type in one match, or one qualifier value of it."""

    type_name: str
    qualifier: str
    value: str
    count: int
    breakdown: list["TeamStatLine"]


class TeamMatchKeyStat(SQLModel):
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
    pct: float | None


class TeamMatchSummary(SQLModel):
    """A match from one team's side."""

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
    goals_for: int | None
    goals_against: int | None
    result: str | None
    xg_for: float
    xg_against: float


class TeamMatchesPublic(SQLModel):
    data: list[TeamMatchSummary]
    count: int


class TeamMatchPublic(TeamMatchSummary):
    """One team's event counts in one match, most frequent first."""

    key_stats: list[TeamMatchKeyStat]
    stats: list[TeamStatLine]


# A key stat's total (core.key_stats), stored by the stats job so the API
# reads it rather than deriving it. Only non-zero totals have a row.
class TeamMatchKeyStatValue(SQLModel, table=True):
    __tablename__ = "team_match_key_stat"
    __table_args__ = (
        ForeignKeyConstraint(
            ["team_id", "match_id"],
            ["team_match_stats.team_id", "team_match_stats.match_id"],
            ondelete="CASCADE",
        ),
    )
    team_id: uuid.UUID = Field(primary_key=True)
    match_id: uuid.UUID = Field(primary_key=True)
    name: str = Field(max_length=100, primary_key=True)
    total: int


class TeamCompetitionSeasonKeyStatValue(SQLModel, table=True):
    __tablename__ = "team_competition_season_key_stat"
    __table_args__ = (
        ForeignKeyConstraint(
            ["team_id", "competition_season_id"],
            [
                "team_competition_season_stats.team_id",
                "team_competition_season_stats.competition_season_id",
            ],
            ondelete="CASCADE",
        ),
    )
    team_id: uuid.UUID = Field(primary_key=True)
    competition_season_id: uuid.UUID = Field(primary_key=True)
    name: str = Field(max_length=100, primary_key=True)
    total: int


class TeamCareerKeyStatValue(SQLModel, table=True):
    __tablename__ = "team_career_key_stat"
    team_id: uuid.UUID = Field(
        foreign_key="team_career_stats.team_id",
        primary_key=True,
        ondelete="CASCADE",
    )
    name: str = Field(max_length=100, primary_key=True)
    total: int


class TeamMatchMetric(SQLModel, table=True):
    __tablename__ = "team_match_metric"
    __table_args__ = (
        ForeignKeyConstraint(
            ["team_id", "match_id"],
            ["team_match_stats.team_id", "team_match_stats.match_id"],
            ondelete="CASCADE",
        ),
    )
    team_id: uuid.UUID = Field(primary_key=True)
    match_id: uuid.UUID = Field(primary_key=True)
    name: str = Field(max_length=100, primary_key=True)
    total: float


class TeamCompetitionSeasonMetric(SQLModel, table=True):
    __tablename__ = "team_competition_season_metric"
    __table_args__ = (
        ForeignKeyConstraint(
            ["team_id", "competition_season_id"],
            [
                "team_competition_season_stats.team_id",
                "team_competition_season_stats.competition_season_id",
            ],
            ondelete="CASCADE",
        ),
    )
    team_id: uuid.UUID = Field(primary_key=True)
    competition_season_id: uuid.UUID = Field(primary_key=True)
    name: str = Field(max_length=100, primary_key=True)
    total: float


class TeamCareerMetric(SQLModel, table=True):
    __tablename__ = "team_career_metric"
    team_id: uuid.UUID = Field(
        foreign_key="team_career_stats.team_id",
        primary_key=True,
        ondelete="CASCADE",
    )
    name: str = Field(max_length=100, primary_key=True)
    total: float
