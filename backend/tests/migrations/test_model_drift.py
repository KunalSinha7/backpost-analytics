"""The models match what the migrations built (#155).

Same scope as `alembic check`: whatever autogenerate would propose, not every
possible difference between the models and the database.
"""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app.core.db import engine
from app.core.schema import include_object, target_metadata


def test_models_match_migrations() -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"compare_type": True, "include_object": include_object},
        )
        assert compare_metadata(context, target_metadata) == []
