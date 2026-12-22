from app.core.queue import (
    INGEST_COMPETITIONS_TASK,
    INGEST_EVENTS_TASK,
    STATS_TASK,
    SYNC_CATALOG_TASK,
    TRANSFORM_ALL_TASK,
    TRANSFORM_TASK,
    remove_old_jobs,
    retry_stalled_jobs,
)
from app.worker.app import procrastinate_app


def test_worker_app_registers_every_task() -> None:
    # The worker is the only process that imports the pipeline tasks; without that import,
    # jobs deferred by name would have no task to run.
    assert {
        INGEST_COMPETITIONS_TASK,
        INGEST_EVENTS_TASK,
        SYNC_CATALOG_TASK,
        STATS_TASK,
        TRANSFORM_ALL_TASK,
        TRANSFORM_TASK,
        retry_stalled_jobs.name,
        remove_old_jobs.name,
    } <= set(procrastinate_app.tasks)
