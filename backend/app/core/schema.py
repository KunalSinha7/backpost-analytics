"""What Alembic compares the database against, shared by env.py and the drift test."""

from sqlmodel import SQLModel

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
import app.core.models.stat_definition  # noqa: F401
import app.core.models.stat_group  # noqa: F401
import app.core.models.team  # noqa: F401
import app.core.models.team_stats  # noqa: F401

target_metadata = SQLModel.metadata


def include_object(object, name, type_, reflected, compare_to):  # noqa: ARG001
    # procrastinate's schema comes from its own Alembic branch
    # (procrastinate.contrib.alembic), and models/job.py declares a
    # procrastinate_jobs stub only for JobError's FK: autogenerate must not
    # touch either. (Not include_name: job_error's reflected FK needs the table.)
    return not (name or "").startswith("procrastinate_")
