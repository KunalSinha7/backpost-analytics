"""add the calculated layer's player stats tables (#131, #125, #126)

Revision ID: b9c0d1e2f3a4
Revises: a8b9c0d1e2f3
Create Date: 2026-12-23 12:00:00.000000

Empty until the stats jobs run: after deploying, `stats_all` fills them (see
CLAUDE.md).
"""

import sqlalchemy as sa
from alembic import op

revision = "b9c0d1e2f3a4"
down_revision = "a8b9c0d1e2f3"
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


def upgrade():
    op.create_table(
        "player_match_stats",
        sa.Column("player_id", sa.Uuid(), nullable=False),
        sa.Column("match_id", sa.Uuid(), nullable=False),
        sa.Column("competition_season_id", sa.Uuid(), nullable=False),
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("started", sa.Boolean(), nullable=False),
        sa.Column("jersey_number", sa.Integer(), nullable=False),
        sa.Column("appeared", sa.Boolean(), nullable=False),
        sa.Column("minutes_played", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["player_id"], ["player.id"]),
        sa.ForeignKeyConstraint(["match_id"], ["soccer_match.id"]),
        sa.ForeignKeyConstraint(
            ["competition_season_id"], ["competition_season.id"]
        ),
        sa.ForeignKeyConstraint(["team_id"], ["team.id"]),
        sa.PrimaryKeyConstraint("player_id", "match_id"),
    )
    op.create_index(
        "ix_player_match_stats_match_id", "player_match_stats", ["match_id"]
    )
    op.create_index(
        "ix_player_match_stats_competition_season_id",
        "player_match_stats",
        ["competition_season_id"],
    )
    op.create_index("ix_player_match_stats_team_id", "player_match_stats", ["team_id"])
    op.create_index(
        "ix_player_match_stats_player_competition_season",
        "player_match_stats",
        ["player_id", "competition_season_id"],
    )
    _counts(
        "player_match_event_count",
        sa.Column("player_id", sa.Uuid(), nullable=False),
        sa.Column("match_id", sa.Uuid(), nullable=False),
        parent="player_match_stats",
    )

    op.create_table(
        "player_competition_season_stats",
        sa.Column("player_id", sa.Uuid(), nullable=False),
        sa.Column("competition_season_id", sa.Uuid(), nullable=False),
        sa.Column("appearances", sa.Integer(), nullable=False),
        sa.Column("minutes_played", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["player_id"], ["player.id"]),
        sa.ForeignKeyConstraint(
            ["competition_season_id"], ["competition_season.id"]
        ),
        sa.PrimaryKeyConstraint("player_id", "competition_season_id"),
    )
    op.create_index(
        "ix_player_competition_season_stats_competition_season_id",
        "player_competition_season_stats",
        ["competition_season_id"],
    )
    _counts(
        "player_competition_season_event_count",
        sa.Column("player_id", sa.Uuid(), nullable=False),
        sa.Column("competition_season_id", sa.Uuid(), nullable=False),
        parent="player_competition_season_stats",
    )

    op.create_table(
        "player_career_stats",
        sa.Column("player_id", sa.Uuid(), nullable=False),
        sa.Column("appearances", sa.Integer(), nullable=False),
        sa.Column("minutes_played", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["player_id"], ["player.id"]),
        sa.PrimaryKeyConstraint("player_id"),
    )
    _counts(
        "player_career_event_count",
        sa.Column("player_id", sa.Uuid(), nullable=False),
        parent="player_career_stats",
    )


def downgrade():
    for table in (
        "player_career_event_count",
        "player_career_stats",
        "player_competition_season_event_count",
        "player_competition_season_stats",
        "player_match_event_count",
        "player_match_stats",
    ):
        op.drop_table(table)
