"""The models match what the migrations built (#155)."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

# Every model module env.py imports, so each table is on the metadata.
import app.core.models.competition  # noqa: F401
import app.core.models.competition_stage  # noqa: F401
import app.core.models.data_source  # noqa: F401
import app.core.models.event  # noqa: F401
import app.core.models.event_relation  # noqa: F401
import app.core.models.frame360  # noqa: F401
import app.core.models.job  # noqa: F401
import app.core.models.lineup  # noqa: F401
import app.core.models.lineup_position  # noqa: F401
import app.core.models.manager  # noqa: F401
import app.core.models.match  # noqa: F401
import app.core.models.match_formation  # noqa: F401
import app.core.models.player  # noqa: F401
import app.core.models.player_stats  # noqa: F401
import app.core.models.position  # noqa: F401
import app.core.models.raw_payload  # noqa: F401
import app.core.models.referee  # noqa: F401
import app.core.models.shot_freeze_frame  # noqa: F401
import app.core.models.stadium  # noqa: F401
import app.core.models.team  # noqa: F401
import app.core.models.team_stats  # noqa: F401
from app.core.db import engine
from app.core.models import SQLModel


def _include_object(_object, name, *_rest):
    # Same filter as app/alembic/env.py: procrastinate's schema is its own
    # Alembic branch, and models/job.py declares a stub of its jobs table.
    return not (name or "").startswith("procrastinate_")


def test_models_match_migrations() -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"compare_type": True, "include_object": _include_object},
        )
        assert compare_metadata(context, SQLModel.metadata) == []
