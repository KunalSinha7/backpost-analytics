"""Run the queued stats jobs in-process, as a worker would."""

from typing import Any

from sqlalchemy import text
from sqlmodel import Session

from app.core.queue import ROLLUP_CAREER_TASK, ROLLUP_TASK, STATS_TASK
from app.stats.tasks import rollup, rollup_career, stats

TASKS: dict[str, Any] = {
    STATS_TASK: stats,
    ROLLUP_TASK: rollup,
    ROLLUP_CAREER_TASK: rollup_career,
}


def run_stats_jobs(db: Session) -> list[str]:
    """Run waiting stats, rollup and rollup_career jobs, oldest first, until
    none are left. Returns the task names in the order they ran."""
    ran: list[str] = []
    while True:
        job = db.execute(
            text(
                "SELECT id, task_name, args FROM procrastinate_jobs"
                " WHERE status = 'todo' AND task_name = ANY(:tasks)"
                " ORDER BY id LIMIT 1"
            ),
            {"tasks": list(TASKS)},
        ).first()
        if job is None:
            db.commit()
            return ran
        # Out of `todo` first: a job enqueued while it runs must be a new one.
        db.execute(
            text("UPDATE procrastinate_jobs SET status = 'succeeded' WHERE id = :id"),
            {"id": job.id},
        )
        db.commit()
        TASKS[job.task_name](**job.args)
        ran.append(job.task_name)
