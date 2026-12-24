"""count events by qualifier value too (#166)

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
Create Date: 2026-12-24 15:00:00.000000

Adds `qualifier` and `value` to the six event-count tables' primary keys.
Existing rows become the per-type totals (both empty). The breakdowns appear
once `stats_all` has run.
"""

import sqlalchemy as sa
from alembic import op

revision = "f3a4b5c6d7e8"
down_revision = "e2f3a4b5c6d7"
branch_labels = None
depends_on = None

# table → the primary key columns before type_name
TABLES = {
    "player_match_event_count": ("player_id", "match_id"),
    "player_competition_season_event_count": ("player_id", "competition_season_id"),
    "player_career_event_count": ("player_id",),
    "team_match_event_count": ("team_id", "match_id"),
    "team_competition_season_event_count": ("team_id", "competition_season_id"),
    "team_career_event_count": ("team_id",),
}


def upgrade() -> None:
    for table, key in TABLES.items():
        for column in ("qualifier", "value"):
            op.add_column(
                table,
                sa.Column(
                    column, sa.String(length=50), nullable=False, server_default=""
                ),
            )
        op.drop_constraint(f"{table}_pkey", table, type_="primary")
        op.create_primary_key(
            f"{table}_pkey", table, [*key, "type_name", "qualifier", "value"]
        )


def downgrade() -> None:
    for table, key in TABLES.items():
        op.execute(f"DELETE FROM {table} WHERE qualifier <> '' OR value <> ''")
        op.drop_constraint(f"{table}_pkey", table, type_="primary")
        op.create_primary_key(f"{table}_pkey", table, [*key, "type_name"])
        op.drop_column(table, "value")
        op.drop_column(table, "qualifier")
