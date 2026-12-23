"""add the calculated layer's team stats tables (#132)

Revision ID: c0d1e2f3a4b5
Revises: b9c0d1e2f3a4
Create Date: 2026-12-23 13:00:00.000000

Empty until the stats jobs run: after deploying, `stats_all` fills them (see
CLAUDE.md).
"""

import sqlalchemy as sa
from alembic import op

revision = "c0d1e2f3a4b5"
down_revision = "b9c0d1e2f3a4"
branch_labels = None
depends_on = None


def _counts(name: str, *key: sa.Column, parent: str) -> None:
    """An event-count child table keyed by `key` + type_name, cascading with
    its parent row."""
    names = [column.name for column in key]
    op.create_table(
        name,
        *key,
        sa.Column("type_name", sa.String(length=100), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            names, [f"{parent}.{n}" for n in names], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint(*names, "type_name"),
    )


def _totals() -> list[sa.Column]:
    return [
        sa.Column(name, sa.Integer(), nullable=False)
        for name in (
            "matches_played",
            "wins",
            "draws",
            "losses",
            "goals_for",
            "goals_against",
        )
    ]


def upgrade():
    op.create_table(
        "team_match_stats",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("match_id", sa.Uuid(), nullable=False),
        sa.Column("competition_season_id", sa.Uuid(), nullable=False),
        sa.Column("opponent_id", sa.Uuid(), nullable=False),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("goals_for", sa.Integer(), nullable=True),
        sa.Column("goals_against", sa.Integer(), nullable=True),
        sa.Column("result", sa.String(length=1), nullable=True),
        sa.ForeignKeyConstraint(["team_id"], ["team.id"]),
        sa.ForeignKeyConstraint(["match_id"], ["soccer_match.id"]),
        sa.ForeignKeyConstraint(
            ["competition_season_id"], ["competition_season.id"]
        ),
        sa.ForeignKeyConstraint(["opponent_id"], ["team.id"]),
        sa.PrimaryKeyConstraint("team_id", "match_id"),
    )
    op.create_index("ix_team_match_stats_match_id", "team_match_stats", ["match_id"])
    op.create_index(
        "ix_team_match_stats_competition_season_id",
        "team_match_stats",
        ["competition_season_id"],
    )
    op.create_index(
        "ix_team_match_stats_opponent_id", "team_match_stats", ["opponent_id"]
    )
    op.create_index(
        "ix_team_match_stats_team_competition_season",
        "team_match_stats",
        ["team_id", "competition_season_id"],
    )
    _counts(
        "team_match_event_count",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("match_id", sa.Uuid(), nullable=False),
        parent="team_match_stats",
    )

    op.create_table(
        "team_competition_season_stats",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("competition_season_id", sa.Uuid(), nullable=False),
        *_totals(),
        sa.ForeignKeyConstraint(["team_id"], ["team.id"]),
        sa.ForeignKeyConstraint(
            ["competition_season_id"], ["competition_season.id"]
        ),
        sa.PrimaryKeyConstraint("team_id", "competition_season_id"),
    )
    op.create_index(
        "ix_team_competition_season_stats_competition_season_id",
        "team_competition_season_stats",
        ["competition_season_id"],
    )
    _counts(
        "team_competition_season_event_count",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("competition_season_id", sa.Uuid(), nullable=False),
        parent="team_competition_season_stats",
    )

    op.create_table(
        "team_career_stats",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        *_totals(),
        sa.ForeignKeyConstraint(["team_id"], ["team.id"]),
        sa.PrimaryKeyConstraint("team_id"),
    )
    _counts(
        "team_career_event_count",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        parent="team_career_stats",
    )


def downgrade():
    for table in (
        "team_career_event_count",
        "team_career_stats",
        "team_competition_season_event_count",
        "team_competition_season_stats",
        "team_match_event_count",
        "team_match_stats",
    ):
        op.drop_table(table)
