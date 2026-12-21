"""per-match transforms: match identity, attrs_fetched_at, cascades (#130)

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
Create Date: 2026-12-22 12:00:00.000000

- `soccer_match.(source_id, external_id)`: the provider's identity a transform
  upserts on, backfilled from `statsbomb_id`.
- `attrs_fetched_at` on the shared entities: a transform overwrites their
  attributes only with a more recently fetched payload's.
- Foreign keys of match-owned rows cascade, so a transform replaces a match's
  rows by deleting its events, lineups, frames and formations.
- `event.raw_event` becomes nullable: transforms stop writing it (dropped in
  cutover step 4, with the other `raw` columns).
"""

import sqlalchemy as sa
from alembic import op

revision = "e6f7a8b9c0d1"
down_revision = "d5e6f7a8b9c0"
branch_labels = None
depends_on = None

ATTRS_TABLES = [
    "team",
    "player",
    "position",
    "referee",
    "stadium",
    "manager",
    "competition_stage",
    "competition",
    "season",
    "competition_season",
]

# (table, constraint, column, referenced table, ON DELETE before this migration)
CASCADES = [
    ("event", "event_match_id_fkey", "match_id", "soccer_match", "NO ACTION"),
    ("frame360", "frame360_match_id_fkey", "match_id", "soccer_match", "NO ACTION"),
    ("frame360", "fk_frame360_event_id_event", "event_id", "event", "NO ACTION"),
    ("lineup", "lineup_match_id_fkey", "match_id", "soccer_match", "NO ACTION"),
    (
        "lineup_position",
        "fk_lineup_position_lineup_id_lineup",
        "lineup_id",
        "lineup",
        "NO ACTION",
    ),
    (
        "match_formation",
        "fk_match_formation_match_id_soccer_match",
        "match_id",
        "soccer_match",
        "NO ACTION",
    ),
    (
        "match_formation",
        "fk_match_formation_event_id_event",
        "event_id",
        "event",
        "NO ACTION",
    ),
    (
        "match_formation_slot",
        "fk_match_formation_slot_match_formation_id_match_formation",
        "match_formation_id",
        "match_formation",
        "NO ACTION",
    ),
    (
        "shot_freeze_frame",
        "fk_shot_freeze_frame_event_id_event",
        "event_id",
        "event",
        "NO ACTION",
    ),
]


def _set_on_delete(cascade: bool) -> None:
    for table, name, column, referenced, before in CASCADES:
        on_delete = "CASCADE" if cascade else before
        op.execute(
            f"ALTER TABLE {table} DROP CONSTRAINT {name},"
            f" ADD CONSTRAINT {name} FOREIGN KEY ({column})"
            f" REFERENCES {referenced}(id) ON DELETE {on_delete}"
        )


def upgrade():
    op.add_column("soccer_match", sa.Column("source_id", sa.Uuid(), nullable=True))
    op.add_column(
        "soccer_match",
        sa.Column("external_id", sa.String(length=64), nullable=True),
    )
    # Every match so far came from StatsBomb. init_db creates the source after
    # migrations run, so make sure it exists before the backfill points at it.
    op.execute(
        "INSERT INTO data_source (id, key, name)"
        " SELECT gen_random_uuid(), 'statsbomb', 'StatsBomb'"
        " WHERE NOT EXISTS (SELECT 1 FROM data_source WHERE key = 'statsbomb')"
    )
    op.execute(
        "UPDATE soccer_match SET external_id = statsbomb_id::text,"
        " source_id = (SELECT id FROM data_source WHERE key = 'statsbomb')"
    )
    op.alter_column("soccer_match", "source_id", nullable=False)
    op.alter_column("soccer_match", "external_id", nullable=False)
    op.create_foreign_key(
        "fk_soccer_match_source_id_data_source",
        "soccer_match",
        "data_source",
        ["source_id"],
        ["id"],
    )
    op.create_unique_constraint(
        "uq_soccer_match_source_ext", "soccer_match", ["source_id", "external_id"]
    )

    for table in ATTRS_TABLES:
        op.add_column(
            table,
            sa.Column("attrs_fetched_at", sa.DateTime(timezone=True), nullable=True),
        )

    _set_on_delete(cascade=True)

    op.alter_column("event", "raw_event", nullable=True)


def downgrade():
    op.execute("UPDATE event SET raw_event = '{}'::jsonb WHERE raw_event IS NULL")
    op.alter_column("event", "raw_event", nullable=False)
    _set_on_delete(cascade=False)
    for table in ATTRS_TABLES:
        op.drop_column(table, "attrs_fetched_at")
    op.drop_constraint("uq_soccer_match_source_ext", "soccer_match", type_="unique")
    op.drop_constraint(
        "fk_soccer_match_source_id_data_source", "soccer_match", type_="foreignkey"
    )
    op.drop_column("soccer_match", "external_id")
    op.drop_column("soccer_match", "source_id")
