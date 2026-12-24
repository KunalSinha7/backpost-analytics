"""stat groups: the page section of each key stat (#166)

Revision ID: a4b5c6d7e8f9
Revises: f3a4b5c6d7e8
Create Date: 2026-12-24 16:00:00.000000

Seeds the sections and the key stats defined in api.services.event_counts.
After this, the rows are the source of truth: edit them to regroup.
"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "a4b5c6d7e8f9"
down_revision = "f3a4b5c6d7e8"
branch_labels = None
depends_on = None

# Module-level so tests can check every key stat is placed.
GROUPS = {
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
    "Midfield": (
        "Passes",
        "Passes completed",
        "Pressures",
        "Ball recoveries",
        "Fouls won",
    ),
    "Defense": (
        "Tackles",
        "Tackles won",
        "Interceptions",
        "Interceptions won",
        "Clearances",
        "Blocks",
        "Fouls committed",
        "Saves",
        "Own goals",
    ),
}


def upgrade() -> None:
    group = op.create_table(
        "stat_group",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    member = op.create_table(
        "stat_group_member",
        sa.Column("stat_name", sa.String(length=100), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["stat_group.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("stat_name"),
    )
    op.create_index(
        op.f("ix_stat_group_member_group_id"), "stat_group_member", ["group_id"]
    )
    groups, members = [], []
    for g, (name, stats) in enumerate(GROUPS.items()):
        group_id = uuid.uuid4()
        groups.append({"id": group_id, "name": name, "position": g})
        members += [
            {"stat_name": stat, "group_id": group_id, "position": i}
            for i, stat in enumerate(stats)
        ]
    op.bulk_insert(group, groups)
    op.bulk_insert(member, members)


def downgrade() -> None:
    op.drop_index(op.f("ix_stat_group_member_group_id"), "stat_group_member")
    op.drop_table("stat_group_member")
    op.drop_table("stat_group")
