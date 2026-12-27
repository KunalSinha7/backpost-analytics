"""a stat in several sections; xG placed like a key stat (#166)

Revision ID: c6d7e8f9a0b1
Revises: b5c6d7e8f9a0
Create Date: 2026-12-24 22:00:00.000000

stat_group_member is keyed on (stat, section), so goals can be in both
Overview and Attacking. xG (and a team's xG against, "xGA") come from the
stats rows but are placed by these tables like key stats.

The rows are edited by hand (docs/data-architecture.md), so the upgrade only
adds the new places, shifting later columns right, and skips a section that
was renamed or a place that already exists.
"""

import sqlalchemy as sa
from alembic import op

revision = "c6d7e8f9a0b1"
down_revision = "b5c6d7e8f9a0"
branch_labels = None
depends_on = None

# (stat, section, column position), added in this order.
ADDED = (
    ("Goals", "Attacking", 0),
    ("xG", "Attacking", 1),
    ("xG", "Overview", 1),
    ("xGA", "Overview", 2),
)


def upgrade() -> None:
    op.drop_constraint("stat_group_member_pkey", "stat_group_member")
    op.create_primary_key(
        "stat_group_member_pkey", "stat_group_member", ["stat_name", "group_id"]
    )
    conn = op.get_bind()
    for stat, section, position in ADDED:
        group_id = conn.execute(
            sa.text("SELECT id FROM stat_group WHERE name = :n"), {"n": section}
        ).scalar_one_or_none()
        placed = conn.execute(
            sa.text(
                "SELECT 1 FROM stat_group_member WHERE stat_name = :s AND group_id = :g"
            ),
            {"s": stat, "g": group_id},
        ).first()
        if group_id is None or placed:
            continue
        params = {"s": stat, "g": group_id, "p": position}
        conn.execute(
            sa.text(
                "UPDATE stat_group_member SET position = position + 1"
                " WHERE group_id = :g AND position >= :p"
            ),
            params,
        )
        conn.execute(
            sa.text(
                "INSERT INTO stat_group_member (stat_name, group_id, position)"
                " VALUES (:s, :g, :p)"
            ),
            params,
        )


def downgrade() -> None:
    # xG isn't a key stat before this revision; a stat in several sections
    # keeps only its first (by section position), as the old key allows one.
    op.execute("DELETE FROM stat_group_member WHERE stat_name IN ('xG', 'xGA')")
    op.execute(
        """
        DELETE FROM stat_group_member m
        USING stat_group g
        WHERE g.id = m.group_id
          AND EXISTS (
            SELECT 1 FROM stat_group_member n JOIN stat_group h ON h.id = n.group_id
            WHERE n.stat_name = m.stat_name
              AND (h.position, h.name) < (g.position, g.name)
          )
        """
    )
    op.drop_constraint("stat_group_member_pkey", "stat_group_member")
    op.create_primary_key("stat_group_member_pkey", "stat_group_member", ["stat_name"])
