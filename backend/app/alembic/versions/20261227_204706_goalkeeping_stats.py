"""goalkeeping stats and section

Revision ID: b987a4315f95
Revises: c6d7e8f9a0b1
Create Date: 2026-12-27 20:47:06.904855

Minutes in goal, goals conceded, clean sheets and xG faced on the player stats
rows, and clean sheets on the team stats rows. Existing rows read 0 until a
stats_all rebuild.

A Goalkeeping section goes first, and Saves moves into it from Defense. The
rows are edited by hand (docs/data-architecture.md), so the upgrade skips a
section that already exists or a place that is taken, and only moves Saves if
it is still in Defense.
"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "b987a4315f95"
down_revision = "c6d7e8f9a0b1"
branch_labels = None
depends_on = None

SECTION = "Goalkeeping"
# In column order.
MEMBERS = (
    "Clean sheets",
    "Goals conceded",
    "xG faced",
    "Goals prevented",
    "Shots on target faced",
    "Saves",
    "Penalties saved",
    "Claims",
    "Punches",
    "Sweeper actions",
    "Smothers",
)

# (table, column, type, server default)
COLUMNS = [
    (table, column, kind, default)
    for table in (
        "player_match_stats",
        "player_competition_season_stats",
        "player_career_stats",
    )
    for column, kind, default in (
        ("minutes_in_goal", sa.Float(), "0"),
        ("goals_conceded", sa.Integer(), "0"),
        (
            ("clean_sheet", sa.Boolean(), "false")
            if table == "player_match_stats"
            else ("clean_sheets", sa.Integer(), "0")
        ),
        ("xg_faced", sa.Float(), "0"),
    )
] + [
    ("team_match_stats", "clean_sheet", sa.Boolean(), "false"),
    ("team_competition_season_stats", "clean_sheets", sa.Integer(), "0"),
    ("team_career_stats", "clean_sheets", sa.Integer(), "0"),
]


def _group_id(conn: sa.Connection, name: str) -> uuid.UUID | None:
    return conn.execute(
        sa.text("SELECT id FROM stat_group WHERE name = :n"), {"n": name}
    ).scalar_one_or_none()


def _remove(conn: sa.Connection, stat: str, group_id: uuid.UUID) -> None:
    """Take a stat out of a section, closing the gap it leaves."""
    position = conn.execute(
        sa.text(
            "DELETE FROM stat_group_member WHERE stat_name = :s AND group_id = :g"
            " RETURNING position"
        ),
        {"s": stat, "g": group_id},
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
    for table, column, kind, default in COLUMNS:
        op.add_column(
            table,
            sa.Column(column, kind, server_default=default, nullable=False),
        )
    conn = op.get_bind()
    if _group_id(conn, SECTION) is None:
        conn.execute(sa.text("UPDATE stat_group SET position = position + 1"))
        conn.execute(
            sa.text("INSERT INTO stat_group (id, name, position) VALUES (:i, :n, 0)"),
            {"i": uuid.uuid4(), "n": SECTION},
        )
    group_id = _group_id(conn, SECTION)
    defense = _group_id(conn, "Defense")
    if defense is not None:
        _remove(conn, "Saves", defense)
    position = conn.execute(
        sa.text(
            "SELECT coalesce(max(position) + 1, 0) FROM stat_group_member"
            " WHERE group_id = :g"
        ),
        {"g": group_id},
    ).scalar_one()
    for stat in MEMBERS:
        inserted = conn.execute(
            sa.text(
                "INSERT INTO stat_group_member (stat_name, group_id, position)"
                " VALUES (:s, :g, :p) ON CONFLICT DO NOTHING RETURNING 1"
            ),
            {"s": stat, "g": group_id, "p": position},
        ).first()
        if inserted:
            position += 1


def downgrade() -> None:
    conn = op.get_bind()
    group_id = _group_id(conn, SECTION)
    if group_id is not None:
        # Its members cascade.
        removed = conn.execute(
            sa.text("DELETE FROM stat_group WHERE id = :g RETURNING position"),
            {"g": group_id},
        ).scalar_one()
        conn.execute(
            sa.text(
                "UPDATE stat_group SET position = position - 1 WHERE position > :p"
            ),
            {"p": removed},
        )
    defense = _group_id(conn, "Defense")
    if defense is not None:
        conn.execute(
            sa.text(
                "INSERT INTO stat_group_member (stat_name, group_id, position)"
                " SELECT 'Saves', :g, coalesce(max(position) + 1, 0)"
                " FROM stat_group_member WHERE group_id = :g"
                " ON CONFLICT DO NOTHING"
            ),
            {"g": defense},
        )
    for table, column, _, _ in reversed(COLUMNS):
        op.drop_column(table, column)
