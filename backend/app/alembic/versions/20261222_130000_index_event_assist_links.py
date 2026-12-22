"""index event's assist links (#130)

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2026-12-22 13:00:00.000000

A transform deletes a match's events. For each one, Postgres looks for other
events pointing at it through the two ON DELETE SET NULL self-references, and
without an index each lookup scans the whole table. Partial, because only a few
events per match have a link.
"""

import sqlalchemy as sa
from alembic import op

revision = "f7a8b9c0d1e2"
down_revision = "e6f7a8b9c0d1"
branch_labels = None
depends_on = None

COLUMNS = ["key_pass_event_id", "assisted_shot_event_id"]


def upgrade():
    for column in COLUMNS:
        op.create_index(
            f"ix_event_{column}",
            "event",
            [column],
            postgresql_where=sa.text(f"{column} IS NOT NULL"),
        )


def downgrade():
    for column in COLUMNS:
        op.drop_index(f"ix_event_{column}", table_name="event")
