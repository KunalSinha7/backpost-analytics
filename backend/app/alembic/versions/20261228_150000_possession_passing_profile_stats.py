"""possession, passing profile & ball retention stats (#200): Passing section
and stat_group_member placements.

Revision ID: a1b2c3d4e5f6
Revises: f9a0b1c2d3e4
Create Date: 2026-12-28 15:00:00.000000

After upgrading, defer `stats_all` (no `transform_all` needed).
"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "f9a0b1c2d3e4"
branch_labels = None
depends_on = None

SECTION = "Passing"
PASSING_MEMBERS = (
    "Short passes",
    "Short passes completed",
    "Medium passes",
    "Medium passes completed",
    "Long passes",
    "Long passes completed",
    "Passes under pressure",
    "Passes under pressure completed",
    "Possession %",
    "Passes / possession",
    "Avg possession (s)",
    "Direct speed (yd/s)",
)

ANCHORED_PLACEMENTS = (
    ("Possession %", "Overview", "xGA"),
    ("Turnovers", "Midfield", "Fouls won"),
    ("Dispossessed", "Midfield", "Turnovers"),
    ("Miscontrols", "Midfield", "Dispossessed"),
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
    conn = op.get_bind()
    group_id = _group_id(conn, SECTION)
    if group_id is None:
        progression_pos = conn.execute(
            sa.text("SELECT position FROM stat_group WHERE name = 'Progression'")
        ).scalar_one_or_none()
        if progression_pos is not None:
            position = progression_pos + 1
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
    for stat in PASSING_MEMBERS:
        inserted = conn.execute(
            sa.text(
                "INSERT INTO stat_group_member (stat_name, group_id, position)"
                " VALUES (:s, :g, :p) ON CONFLICT DO NOTHING RETURNING 1"
            ),
            {"s": stat, "g": group_id, "p": member_pos},
        ).first()
        if inserted:
            member_pos += 1

    for stat_name, group_name, anchor in ANCHORED_PLACEMENTS:
        _insert_after(conn, stat_name, group_name, anchor)


def downgrade() -> None:
    conn = op.get_bind()
    for stat_name, group_name, _ in reversed(ANCHORED_PLACEMENTS):
        _remove(conn, stat_name, group_name)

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

    for stat in PASSING_MEMBERS:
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
