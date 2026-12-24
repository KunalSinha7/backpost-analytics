"""a stat in several sections; xG placed like a key stat (#166)

Revision ID: c6d7e8f9a0b1
Revises: b5c6d7e8f9a0
Create Date: 2026-12-24 22:00:00.000000

stat_group_member is keyed on (stat, section), so goals can be in both
Overview and Attacking. xG (and a team's xG against, "xGA") come from the
stats rows but are placed by these tables like key stats.
"""

import sqlalchemy as sa
from alembic import op

revision = "c6d7e8f9a0b1"
down_revision = "b5c6d7e8f9a0"
branch_labels = None
depends_on = None

# Section → its stats in column order, after this revision and before it.
AFTER = {
    "Overview": ("Goals", "xG", "xGA", "Assists", "Yellow cards", "Red cards"),
    "Attacking": (
        "Goals",
        "xG",
        "Shots",
        "Shots on target",
        "Key passes",
        "Crosses",
        "Dribbles",
        "Dribbles completed",
        "Opponent own goals",
    ),
}
BEFORE = {
    "Overview": ("Goals", "Assists", "Yellow cards", "Red cards"),
    "Attacking": (
        "Shots",
        "Shots on target",
        "Key passes",
        "Crosses",
        "Dribbles",
        "Dribbles completed",
        "Opponent own goals",
    ),
}


def _place(layout: dict[str, tuple[str, ...]]) -> None:
    """Make these sections' members exactly `layout`, in order."""
    conn = op.get_bind()
    for section, stats in layout.items():
        group_id = conn.execute(
            sa.text("SELECT id FROM stat_group WHERE name = :n"), {"n": section}
        ).scalar_one()
        conn.execute(
            sa.text("DELETE FROM stat_group_member WHERE group_id = :g"),
            {"g": group_id},
        )
        for position, stat in enumerate(stats):
            conn.execute(
                sa.text(
                    "INSERT INTO stat_group_member (stat_name, group_id, position)"
                    " VALUES (:s, :g, :p)"
                ),
                {"s": stat, "g": group_id, "p": position},
            )


def upgrade() -> None:
    op.drop_constraint("stat_group_member_pkey", "stat_group_member")
    op.create_primary_key(
        "stat_group_member_pkey", "stat_group_member", ["stat_name", "group_id"]
    )
    _place(AFTER)


def downgrade() -> None:
    _place(BEFORE)
    op.drop_constraint("stat_group_member_pkey", "stat_group_member")
    op.create_primary_key("stat_group_member_pkey", "stat_group_member", ["stat_name"])
