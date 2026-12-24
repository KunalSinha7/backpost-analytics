"""drop the legacy raw columns and combined managers (#130 cutover step 4)

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-12-24 12:00:00.000000

Transforms parse `raw_payload` since #130, so nothing reads or writes the
`raw` / `raw_event` columns. Pre-#130 ingestion also created one manager per
team that listed several, keyed on statsbombpy's joined id ("1000947, 1617");
transforms link the first manager instead, which leaves those rows
unreferenced. Real StatsBomb manager ids are integers, so a comma in
`external_id` only matches them, and the NOT EXISTS keeps any row a match
still points at.

Stop the worker before upgrading: dropping a column takes an ACCESS
EXCLUSIVE lock on `event`, which running transforms would block or wait for.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e2f3a4b5c6d7"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None

COLUMNS = {
    "event": "raw_event",
    "lineup": "raw",
    "soccer_match": "raw",
    "competition_season": "raw",
}


# Module-level so tests/migrations/test_drop_raw_columns.py can run it.
DELETE_COMBINED_MANAGERS = """
    DELETE FROM manager m
    WHERE m.external_id LIKE '%,%'
      AND NOT EXISTS (
        SELECT 1 FROM soccer_match s
        WHERE s.home_manager_id = m.id OR s.away_manager_id = m.id
      )
"""


def upgrade():
    # Fail fast if a transform holds `event`, rather than queueing the drop's
    # ACCESS EXCLUSIVE lock and blocking every API read behind it.
    op.execute("SET LOCAL lock_timeout = '10s'")
    for table, column in COLUMNS.items():
        op.drop_column(table, column)
    op.execute(DELETE_COMBINED_MANAGERS)


def downgrade():
    # The columns come back empty and the deleted managers aren't restored:
    # neither was read by anything after #130.
    for table, column in COLUMNS.items():
        op.add_column(table, sa.Column(column, postgresql.JSONB(), nullable=True))
