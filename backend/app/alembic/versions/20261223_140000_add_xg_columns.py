"""add xG to the calculated layer's player and team stats tables (#133)

Revision ID: d1e2f3a4b5c6
Revises: c0d1e2f3a4b5
Create Date: 2026-12-23 14:00:00.000000

Existing rows get 0 until the stats jobs rebuild them: after deploying,
`stats_all` fills them (see CLAUDE.md).
"""

import sqlalchemy as sa
from alembic import op

revision = "d1e2f3a4b5c6"
down_revision = "c0d1e2f3a4b5"
branch_labels = None
depends_on = None

COLUMNS = {
    "player_match_stats": ("xg",),
    "player_competition_season_stats": ("xg",),
    "player_career_stats": ("xg",),
    "team_match_stats": ("xg_for", "xg_against"),
    "team_competition_season_stats": ("xg_for", "xg_against"),
    "team_career_stats": ("xg_for", "xg_against"),
}


def upgrade():
    for table, names in COLUMNS.items():
        for name in names:
            op.add_column(
                table,
                sa.Column(name, sa.Float(), nullable=False, server_default="0"),
            )


def downgrade():
    for table, names in COLUMNS.items():
        for name in names:
            op.drop_column(table, name)
