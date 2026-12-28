"""analytics foundations (#197): aerial duel and ball recovery flags,
shot end_location_z, generic *_metric tables, and stat_group placements.

Revision ID: d7e8f9a0b1c2
Revises: b987a4315f95
Create Date: 2026-12-28 12:00:00.000000

After upgrading, defer `transform_all`, and once it drains, defer `stats_all`.
"""

import uuid

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

revision = "d7e8f9a0b1c2"
down_revision = "b987a4315f95"
branch_labels = None
depends_on = None

EVENT_COLUMNS = (
    ("end_location_z", sa.Float()),
    ("pass_aerial_won", sa.Boolean()),
    ("clearance_aerial_won", sa.Boolean()),
    ("shot_aerial_won", sa.Boolean()),
    ("miscontrol_aerial_won", sa.Boolean()),
    ("ball_recovery_recovery_failure", sa.Boolean()),
    ("ball_recovery_offensive", sa.Boolean()),
)

# (stat_name, group_name, anchor_stat_name)
STAT_PLACEMENTS = (
    ("Crosses completed", "Attacking", "Crosses"),
    ("Aerial duels", "Defense", "Tackles won"),
    ("Aerial duels won", "Defense", "Aerial duels"),
)


def _group_id(conn: sa.Connection, name: str) -> uuid.UUID | None:
    return conn.execute(
        sa.text("SELECT id FROM stat_group WHERE name = :n"), {"n": name}
    ).scalar_one_or_none()


def _insert_after(
    conn: sa.Connection, stat_name: str, group_name: str, anchor: str
) -> None:
    group_id = _group_id(conn, group_name)
    if group_id is None:
        return
    exists = conn.execute(
        sa.text(
            "SELECT 1 FROM stat_group_member WHERE stat_name = :s AND group_id = :g"
        ),
        {"s": stat_name, "g": group_id},
    ).first()
    if exists:
        return
    anchor_pos = conn.execute(
        sa.text(
            "SELECT position FROM stat_group_member"
            " WHERE stat_name = :a AND group_id = :g"
        ),
        {"a": anchor, "g": group_id},
    ).scalar_one_or_none()
    if anchor_pos is not None:
        position = anchor_pos + 1
        conn.execute(
            sa.text(
                "UPDATE stat_group_member SET position = position + 1"
                " WHERE group_id = :g AND position >= :p"
            ),
            {"g": group_id, "p": position},
        )
    else:
        position = conn.execute(
            sa.text(
                "SELECT coalesce(max(position) + 1, 0) FROM stat_group_member"
                " WHERE group_id = :g"
            ),
            {"g": group_id},
        ).scalar_one()
    conn.execute(
        sa.text(
            "INSERT INTO stat_group_member (stat_name, group_id, position)"
            " VALUES (:s, :g, :p)"
        ),
        {"s": stat_name, "g": group_id, "p": position},
    )


def _remove(conn: sa.Connection, stat_name: str, group_name: str) -> None:
    group_id = _group_id(conn, group_name)
    if group_id is None:
        return
    position = conn.execute(
        sa.text(
            "DELETE FROM stat_group_member WHERE stat_name = :s AND group_id = :g"
            " RETURNING position"
        ),
        {"s": stat_name, "g": group_id},
    ).scalar_one_or_none()
    if position is not None:
        conn.execute(
            sa.text(
                "UPDATE stat_group_member SET position = position - 1"
                " WHERE group_id = :g AND position > :p"
            ),
            {"g": group_id, "p": position},
        )


def upgrade() -> None:
    for column, kind in EVENT_COLUMNS:
        op.add_column("event", sa.Column(column, kind, nullable=True))

    op.create_table(
        "player_match_metric",
        sa.Column("player_id", sa.Uuid(), nullable=False),
        sa.Column("match_id", sa.Uuid(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["player_id", "match_id"],
            ["player_match_stats.player_id", "player_match_stats.match_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("player_id", "match_id", "name"),
    )
    op.create_table(
        "player_competition_season_metric",
        sa.Column("player_id", sa.Uuid(), nullable=False),
        sa.Column("competition_season_id", sa.Uuid(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["player_id", "competition_season_id"],
            [
                "player_competition_season_stats.player_id",
                "player_competition_season_stats.competition_season_id",
            ],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("player_id", "competition_season_id", "name"),
    )
    op.create_table(
        "player_career_metric",
        sa.Column("player_id", sa.Uuid(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["player_id"],
            ["player_career_stats.player_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("player_id", "name"),
    )
    op.create_table(
        "team_match_metric",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("match_id", sa.Uuid(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["team_id", "match_id"],
            ["team_match_stats.team_id", "team_match_stats.match_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("team_id", "match_id", "name"),
    )
    op.create_table(
        "team_competition_season_metric",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("competition_season_id", sa.Uuid(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["team_id", "competition_season_id"],
            [
                "team_competition_season_stats.team_id",
                "team_competition_season_stats.competition_season_id",
            ],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("team_id", "competition_season_id", "name"),
    )
    op.create_table(
        "team_career_metric",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["team_career_stats.team_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("team_id", "name"),
    )

    conn = op.get_bind()
    for stat_name, group_name, anchor in STAT_PLACEMENTS:
        _insert_after(conn, stat_name, group_name, anchor)


def downgrade() -> None:
    conn = op.get_bind()
    for stat_name, group_name, _ in reversed(STAT_PLACEMENTS):
        _remove(conn, stat_name, group_name)

    op.drop_table("team_career_metric")
    op.drop_table("team_competition_season_metric")
    op.drop_table("team_match_metric")
    op.drop_table("player_career_metric")
    op.drop_table("player_competition_season_metric")
    op.drop_table("player_match_metric")

    for column, _ in reversed(EVENT_COLUMNS):
        op.drop_column("event", column)
