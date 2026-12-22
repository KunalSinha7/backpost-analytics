"""frame360.event_id: ON DELETE SET NULL (#130)

Revision ID: a8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-12-22 14:00:00.000000

A transform replaces a match's events without touching its frames when the
frames weren't fetched, so deleting an event must not delete its frame. The
transform links them again afterwards.
"""

from alembic import op

revision = "a8b9c0d1e2f3"
down_revision = "f7a8b9c0d1e2"
branch_labels = None
depends_on = None


def _set_on_delete(action: str) -> None:
    op.execute(
        "ALTER TABLE frame360 DROP CONSTRAINT fk_frame360_event_id_event,"
        " ADD CONSTRAINT fk_frame360_event_id_event FOREIGN KEY (event_id)"
        f" REFERENCES event(id) ON DELETE {action}"
    )


def upgrade():
    _set_on_delete("SET NULL")


def downgrade():
    _set_on_delete("CASCADE")
