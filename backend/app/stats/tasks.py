"""Stats tasks, registered on core's procrastinate app. Only the worker imports
this module; transform defers `stats` by name (JobService.enqueue_stats), and
the stats jobs defer the rollups the same way.

Each job uses its key as `queueing_lock` and `lock` (`stats:match:<id>`,
`rollup:<entity>:<id>:<competition season>`, `rollup_career:<entity>:<id>`),
and takes the matching advisory lock inside its transaction (StatsService).
"""

import uuid

import psycopg
import sqlalchemy.exc
from procrastinate import RetryStrategy
from sqlmodel import Session

from app.core.db import engine
from app.core.queue import (
    ROLLUP_CAREER_TASK,
    ROLLUP_TASK,
    STATS_ALL_TASK,
    STATS_TASK,
    procrastinate_app,
)
from app.stats.services.stats import StatsService

# Database connection errors and deadlocks (an OperationalError too) only.
STATS_RETRY = RetryStrategy(
    max_attempts=5,
    exponential_wait=4,
    retry_exceptions={sqlalchemy.exc.OperationalError, psycopg.OperationalError},
)


@procrastinate_app.task(name=STATS_TASK, retry=STATS_RETRY)
def stats(match_id: str) -> int:
    """Rebuild one match's per-match rows. Returns the number of rollups
    enqueued."""
    with Session(engine) as session:
        rollups = StatsService(session).rebuild_match(uuid.UUID(match_id))
        session.commit()
    return rollups


@procrastinate_app.task(name=ROLLUP_TASK, retry=STATS_RETRY)
def rollup(entity: str, entity_id: str, competition_season_id: str) -> None:
    """Re-sum one entity's competition season row from its per-match rows."""
    with Session(engine) as session:
        StatsService(session).rollup(
            entity, uuid.UUID(entity_id), uuid.UUID(competition_season_id)
        )
        session.commit()


@procrastinate_app.task(name=ROLLUP_CAREER_TASK, retry=STATS_RETRY)
def rollup_career(entity: str, entity_id: str) -> None:
    """Re-sum one entity's career row from its competition season rows."""
    with Session(engine) as session:
        StatsService(session).rollup_career(entity, uuid.UUID(entity_id))
        session.commit()


@procrastinate_app.task(name=STATS_ALL_TASK, lock=STATS_ALL_TASK)
def stats_all() -> dict[str, int]:
    """Enqueue `stats` for every clean match and a rollup for every existing
    season and career row: the #131 cutover, or a rebuild after a stats
    change. Run it with
    `python -m app.worker --app=app.worker.app.procrastinate_app defer stats_all`.
    """
    with Session(engine) as session:
        counts = StatsService(session).enqueue_all()
        session.commit()
    return counts
