"""ball progression & territory stats (#198): Progression section and
stat_group_member placements.

Revision ID: e8f9a0b1c2d3
Revises: d7e8f9a0b1c2
Create Date: 2026-12-28 13:00:00.000000

After upgrading, defer `stats_all` (no `transform_all` needed).
"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "e8f9a0b1c2d3"
down_revision = "d7e8f9a0b1c2"
branch_labels = None
depends_on = None

SECTION = "Progression"
MEMBERS = (
    "Progressive passes",
    "Progressive pass distance",
    "Progressive passes received",
    "Progressive carries",
    "Progressive carry distance",
    "Passes into final third",
    "Carries into final third",
    "Passes into penalty area",
    "Carries into penalty area",
    "Deep completions",
    "Opponents bypassed",
    "Final third passes",
    "Touches (Def 3rd)",
    "Touches (Mid 3rd)",
    "Touches (Att 3rd)",
    "Touches (Att Pen)",
)


def _group_id(conn: sa.Connection, name: str) -> uuid.UUID | None:
    return conn.execute(
        sa.text("SELECT id FROM stat_group WHERE name = :n"), {"n": name}
    ).scalar_one_or_none()


def upgrade() -> None:
    conn = op.get_bind()
    group_id = _group_id(conn, SECTION)
    if group_id is None:
        attacking_pos = conn.execute(
            sa.text("SELECT position FROM stat_group WHERE name = 'Attacking'")
        ).scalar_one_or_none()
        if attacking_pos is not None:
            position = attacking_pos + 1
            conn.execute(
                sa.text(
                    "UPDATE stat_group SET position = position + 1"
                    " WHERE position >= :p"
                ),
                {"p": position},
            )
        else:
            position = conn.execute(
                sa.text("SELECT coalesce(max(position) + 1, 0) FROM stat_group")
            ).scalar_one()
        group_id = uuid.uuid4()
        conn.execute(
            sa.text("INSERT INTO stat_group (id, name, position) VALUES (:i, :n, :p)"),
            {"i": group_id, "n": SECTION, "p": position},
        )

    member_pos = conn.execute(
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
            {"s": stat, "g": group_id, "p": member_pos},
        ).first()
        if inserted:
            member_pos += 1


def downgrade() -> None:
    conn = op.get_bind()
    group_id = _group_id(conn, SECTION)
    if group_id is not None:
        removed_pos = conn.execute(
            sa.text("DELETE FROM stat_group WHERE id = :g RETURNING position"),
            {"g": group_id},
        ).scalar_one()
        conn.execute(
            sa.text(
                "UPDATE stat_group SET position = position - 1 WHERE position > :p"
            ),
            {"p": removed_pos},
        )

    for stat in MEMBERS:
        removed = conn.execute(
            sa.text(
                "DELETE FROM stat_group_member WHERE stat_name = :s"
                " RETURNING group_id, position"
            ),
            {"s": stat},
        ).all()
        for gid, pos in removed:
            conn.execute(
                sa.text(
                    "UPDATE stat_group_member SET position = position - 1"
                    " WHERE group_id = :g AND position > :p"
                ),
                {"g": gid, "p": pos},
            )
