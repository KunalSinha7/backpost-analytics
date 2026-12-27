"""on-target xG faced, for goals prevented

Revision ID: 2db3ff443a0d
Revises: b987a4315f95
Create Date: 2026-12-27 21:00:27

Goals prevented is the xG of the on-target shots a keeper faced less the goals
scored past them, so blocked and wide shots don't count as goals prevented.
The player rows get the on-target part of xG faced, and the team rows the
on-target part of xG against. Existing rows read 0 until a stats_all rebuild.
"""

import sqlalchemy as sa
from alembic import op

revision = "2db3ff443a0d"
down_revision = "b987a4315f95"
branch_labels = None
depends_on = None

COLUMNS = (
    ("player_match_stats", "xg_faced_on_target"),
    ("player_competition_season_stats", "xg_faced_on_target"),
    ("player_career_stats", "xg_faced_on_target"),
    ("team_match_stats", "xg_against_on_target"),
    ("team_competition_season_stats", "xg_against_on_target"),
    ("team_career_stats", "xg_against_on_target"),
)


def upgrade() -> None:
    for table, column in COLUMNS:
        op.add_column(
            table, sa.Column(column, sa.Float(), server_default="0", nullable=False)
        )


def downgrade() -> None:
    for table, column in reversed(COLUMNS):
        op.drop_column(table, column)
