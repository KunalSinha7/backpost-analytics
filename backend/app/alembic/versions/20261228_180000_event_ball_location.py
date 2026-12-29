"""event ball_location_x and ball_location_y columns (#213 / Option A).

Revision ID: d4e5f6a1b2c3
Revises: c3d4e5f6a1b2
Create Date: 2026-12-28 18:00:00.000000

After upgrading, defer `transform_all` to backfill `ball_location_x/y` and
normalize 180-degree flipped `frame360` orientation (#213).
"""

import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a1b2c3"
down_revision = "c3d4e5f6a1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("event", sa.Column("ball_location_x", sa.Float(), nullable=True))
    op.add_column("event", sa.Column("ball_location_y", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("event", "ball_location_y")
    op.drop_column("event", "ball_location_x")
