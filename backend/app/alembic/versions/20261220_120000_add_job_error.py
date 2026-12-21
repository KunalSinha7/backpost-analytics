"""add job_error: the error of each failed procrastinate job attempt (#127)

Revision ID: b7c1d2e3f4a5
Revises: 3a71c4e9d052
Create Date: 2026-12-20 12:00:00.000000

procrastinate only logs a failed attempt's exception. A task middleware
(`app.core.queue.record_job_error`) stores it here instead: a short
summary that the API returns, and the full traceback. The FK to
`procrastinate_jobs` needs procrastinate's Alembic branch first, hence
`depends_on`; ON DELETE CASCADE drops the errors with their job.
"""

import sqlalchemy as sa
from alembic import op

revision = "b7c1d2e3f4a5"
down_revision = "3a71c4e9d052"
branch_labels = None
# procrastinate_0000 creates procrastinate_jobs.
depends_on = "procrastinate_0000"


def upgrade():
    op.create_table(
        "job_error",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.BigInteger(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("task_name", sa.String(length=128), nullable=False),
        # Short "<Type>: <message>" for the API; the full traceback stays here.
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("traceback", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"], ["procrastinate_jobs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_job_error_job_id", "job_error", ["job_id"])


def downgrade():
    op.drop_index("ix_job_error_job_id", table_name="job_error")
    op.drop_table("job_error")
