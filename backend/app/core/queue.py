"""The procrastinate app: the API defers jobs and reads their status through it,
and the worker (`python -m app.worker ... worker`) runs them.

Each module registers its own tasks on this app (ingest: app.ingestion.tasks,
transform: app.transform.tasks, stats: app.stats.tasks), and only the worker
(app.worker.app) imports them. Everyone else defers by task name, so they don't
import the module that owns the task.
"""

import logging
import traceback
from typing import Any

from procrastinate import App, JobContext, PsycopgConnector, builtin_tasks
from procrastinate.middleware import SyncCallNext
from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.core.models.job import JobError

# Names of tasks deferred by name, shared by their definitions and JobService.
INGEST_COMPETITIONS_TASK = "ingest_competitions"
INGEST_EVENTS_TASK = "ingest_events"
SYNC_CATALOG_TASK = "sync_catalog"
TRANSFORM_TASK = "transform"
TRANSFORM_ALL_TASK = "transform_all"
STATS_TASK = "stats"
STATS_ALL_TASK = "stats_all"
ROLLUP_TASK = "rollup"
ROLLUP_CAREER_TASK = "rollup_career"

logger = logging.getLogger(__name__)

# Keeps the end of the traceback, where the exception is.
MAX_TRACEBACK_LENGTH = 10_000
MAX_SUMMARY_LENGTH = 500


def record_job_error(call_next: SyncCallNext, context: JobContext, _worker: Any) -> Any:
    """Task middleware: store a failed attempt's error, then re-raise so
    procrastinate retries or fails the job as usual."""
    try:
        return call_next()
    except Exception as exc:
        job = context.job
        try:
            assert job.id is not None
            with Session(engine) as session:
                session.add(
                    JobError(
                        job_id=job.id,
                        # procrastinate counts an attempt once it has finished.
                        attempt=job.attempts + 1,
                        task_name=job.task_name,
                        # Postgres text can't hold NUL bytes.
                        summary=f"{type(exc).__name__}: {exc}".replace("\x00", "")[
                            :MAX_SUMMARY_LENGTH
                        ],
                        traceback=traceback.format_exc().replace("\x00", "")[
                            -MAX_TRACEBACK_LENGTH:
                        ],
                    )
                )
                session.commit()
        except Exception:
            # Never let bookkeeping replace the task's own error.
            logger.exception("Could not record the error of job %s", job.id)
        raise


# psycopg takes a libpq URI, without SQLAlchemy's "+psycopg" driver suffix.
_conninfo = str(settings.SQLALCHEMY_DATABASE_URI).replace(
    "postgresql+psycopg://", "postgresql://", 1
)

procrastinate_app = App(
    connector=PsycopgConnector(conninfo=_conninfo),
    worker_defaults={"task_middleware": [record_job_error]},
)


# Procrastinate's documented recipe for jobs left in `doing` by a worker that
# died: put them back in the queue once the worker's heartbeat is stale.
# priority=100 so it runs before queued ingest jobs.
@procrastinate_app.periodic(cron="*/10 * * * *")
@procrastinate_app.task(
    # The name these periodic tasks got by default in app.worker.tasks, kept
    # so queued jobs and procrastinate's periodic-defer history still match.
    name="app.worker.tasks.retry_stalled_jobs",
    queueing_lock="retry_stalled_jobs",
    pass_context=True,
    priority=100,
)
async def retry_stalled_jobs(context: JobContext, timestamp: int) -> None:  # noqa: ARG001
    stalled_jobs = await procrastinate_app.job_manager.get_stalled_jobs()
    for job in stalled_jobs:
        await procrastinate_app.job_manager.retry_job(job)


# Procrastinate's documented retention recipe: drop succeeded jobs after 30
# days (their job_error rows cascade). Failed jobs are kept for inspection.
@procrastinate_app.periodic(cron="0 3 * * *")
@procrastinate_app.task(
    name="app.worker.tasks.remove_old_jobs",
    queueing_lock="remove_old_jobs",
    pass_context=True,
)
async def remove_old_jobs(context: JobContext, timestamp: int) -> None:  # noqa: ARG001
    await builtin_tasks.remove_old_jobs(context, max_hours=720, remove_failed=False)
