"""add raw_payload.source_version (#129)

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
Create Date: 2026-12-21 13:00:00.000000

The match `last_updated` (`last_updated_360` for frames) that an events,
lineups or frames row was fetched under, so the refetch rule doesn't depend
on when the match's own `matches` row was written.
"""

import sqlalchemy as sa
from alembic import op

revision = "d5e6f7a8b9c0"
down_revision = "c4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "raw_payload",
        sa.Column("source_version", sa.String(length=64), nullable=True),
    )


def downgrade():
    op.drop_column("raw_payload", "source_version")
