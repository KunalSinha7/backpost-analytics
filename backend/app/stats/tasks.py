"""Stats tasks, registered on core's procrastinate app. Only the worker imports
this module; transform defers them by name (JobService.enqueue_stats)."""

from app.core.queue import STATS_TASK, procrastinate_app


@procrastinate_app.task(name=STATS_TASK)
def stats(match_id: str) -> None:  # noqa: ARG001
    """No-op until P4 (#131) builds the calculated tables. Until then it only
    drains the jobs each match transform enqueues."""
