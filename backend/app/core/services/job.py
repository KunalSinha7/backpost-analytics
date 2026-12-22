import uuid
from typing import Any

from procrastinate.exceptions import AlreadyEnqueued
from procrastinate.jobs import Job, Status
from sqlalchemy import text
from sqlmodel import Session, col, select

from app.core.models.job import JobError, JobPublic, JobStats
from app.core.queue import (
    INGEST_COMPETITIONS_TASK,
    INGEST_EVENTS_TASK,
    ROLLUP_CAREER_TASK,
    ROLLUP_TASK,
    STATS_TASK,
    SYNC_CATALOG_TASK,
    TRANSFORM_TASK,
    procrastinate_app,
)


class JobService:
    """Defer jobs by name and read them, for the API and for pipeline jobs
    that enqueue the next step (ingestion enqueues transform, transform
    enqueues stats, stats enqueues rollup, rollup enqueues rollup_career).

    Defers join the caller's transaction and don't commit, so a job and the
    rows written with it commit (or roll back) together.

    Tasks are deferred by name, so the API doesn't import the module that
    defines them. Retries are configured on the task definition and applied
    by the worker, which has every task registered (app.worker.app).
    """

    def __init__(self, session: Session) -> None:
        self.session = session
        self.manager = procrastinate_app.job_manager

    def enqueue_ingest_competitions(self) -> JobPublic:
        return self._defer(INGEST_COMPETITIONS_TASK, "ingest_competitions:statsbomb")

    def enqueue_ingest_events(
        self, competition_statsbomb_id: int, season_id: int
    ) -> JobPublic:
        return self._defer(
            INGEST_EVENTS_TASK,
            f"ingest_events:statsbomb:{competition_statsbomb_id}:{season_id}",
            competition_statsbomb_id=competition_statsbomb_id,
            season_id=season_id,
        )

    def enqueue_sync_catalog(self) -> JobPublic:
        return self._defer(SYNC_CATALOG_TASK, SYNC_CATALOG_TASK)

    def enqueue_transform(
        self, source_key: str, entity: str, external_id: str
    ) -> JobPublic:
        """One transform per entity, e.g. ("statsbomb", "match", "3788741")."""
        return self._defer(
            TRANSFORM_TASK,
            f"transform:{entity}:{source_key}:{external_id}",
            source_key=source_key,
            entity=entity,
            external_id=external_id,
        )

    def enqueue_stats(self, match_id: uuid.UUID) -> JobPublic:
        """One stats job per clean match, keyed like its transform."""
        return self._defer(
            STATS_TASK, f"stats:match:{match_id}", match_id=str(match_id)
        )

    def enqueue_rollup(
        self, entity: str, entity_id: uuid.UUID, competition_season_id: uuid.UUID
    ) -> JobPublic:
        """One rollup per (entity, competition season), e.g. a player's
        season row. The key is also the rollup's advisory lock."""
        return self._defer(
            ROLLUP_TASK,
            rollup_key(entity, entity_id, competition_season_id),
            entity=entity,
            entity_id=str(entity_id),
            competition_season_id=str(competition_season_id),
        )

    def enqueue_rollup_career(self, entity: str, entity_id: uuid.UUID) -> JobPublic:
        """One career rollup per entity, whatever the competition season."""
        return self._defer(
            ROLLUP_CAREER_TASK,
            rollup_career_key(entity, entity_id),
            entity=entity,
            entity_id=str(entity_id),
        )

    def _defer(self, task_name: str, key: str, **kwargs: Any) -> JobPublic:
        new_job = procrastinate_app.configure_task(
            task_name, lock=key, queueing_lock=key
        ).make_new_job(**kwargs)
        # Twice at most: the waiting job that blocked the first try can start
        # (and so stop blocking) before we look it up.
        for _ in range(2):
            try:
                # A savepoint, because the failed insert would otherwise abort
                # the caller's whole transaction. It is emitted when the
                # connection is requested, so that happens inside the block.
                with self.session.begin_nested():
                    connection = self.session.connection().connection.driver_connection
                    job = self.manager.defer_job(new_job, connection=connection)
                return self._public([job])[0]
            except AlreadyEnqueued:
                # An identical job is already waiting (or has just started):
                # return it instead.
                existing = self.manager.list_jobs(
                    queueing_lock=key, status=Status.TODO.value
                ) or self.manager.list_jobs(lock=key, status=Status.DOING.value)
                if existing:
                    return self._public([max(existing, key=_job_id)])[0]
        raise RuntimeError(f"Could not defer or find a job for {key}")

    def get(self, job_id: int) -> JobPublic | None:
        return next(iter(self._public(self.manager.list_jobs(id=job_id))), None)

    def list_jobs(
        self,
        *,
        status: Status | None = None,
        task_name: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[JobPublic], int]:
        """Newest first. Paged in SQL: procrastinate 3.12's list_jobs has no
        paging and returns every matching job. Rows become procrastinate's own
        Job, from the columns its list_jobs query selects."""
        params = {
            "status": status.value if status else None,
            "task_name": task_name,
            "skip": skip,
            "limit": limit,
        }
        where = (
            " WHERE (CAST(:status AS procrastinate_job_status) IS NULL"
            " OR status = CAST(:status AS procrastinate_job_status))"
            " AND (CAST(:task_name AS varchar) IS NULL OR task_name = :task_name)"
        )
        rows = self.session.execute(
            text(
                "SELECT id, queue_name, task_name, priority, lock, lock_mode,"
                " queueing_lock, args, status, scheduled_at, attempts,"
                " abort_requested, worker_id FROM procrastinate_jobs"
                + where
                + " ORDER BY id DESC LIMIT :limit OFFSET :skip"
            ),
            params,
        ).mappings()
        jobs = [Job.from_row(dict(row)) for row in rows]
        count = self.session.execute(
            text("SELECT count(*) FROM procrastinate_jobs" + where), params
        ).scalar_one()
        return self._public(jobs), count

    def stats(self) -> JobStats:
        queues = list(self.manager.list_queues())
        counts = {
            status.value: sum(queue[status.value] for queue in queues)
            for status in Status
            if status is not Status.ABORTING
        }
        # When the oldest waiting job was deferred, from procrastinate's event log.
        oldest_todo_age_seconds = self.session.execute(
            text(
                "SELECT extract(epoch FROM now() - min(e.at))"
                " FROM procrastinate_jobs j"
                " JOIN procrastinate_events e"
                " ON e.job_id = j.id AND e.type = 'deferred'"
                " WHERE j.status = 'todo'"
            )
        ).scalar_one()
        return JobStats(
            **counts,
            oldest_todo_age_seconds=(
                None
                if oldest_todo_age_seconds is None
                else float(oldest_todo_age_seconds)
            ),
        )

    def _public(self, jobs: list[Job]) -> list[JobPublic]:
        """Jobs with the error of their latest failed attempt, if any."""
        errors = self.session.exec(
            select(JobError)
            .where(col(JobError.job_id).in_([job.id for job in jobs]))
            .order_by(col(JobError.job_id), col(JobError.attempt).desc())
            .distinct(col(JobError.job_id))
        ).all()
        last_error = {e.job_id: e.summary for e in errors}
        return [
            JobPublic.model_validate(
                job,
                from_attributes=True,
                update={"last_error": last_error.get(_job_id(job))},
            )
            for job in jobs
        ]


def rollup_key(
    entity: str, entity_id: uuid.UUID, competition_season_id: uuid.UUID
) -> str:
    return f"{ROLLUP_TASK}:{entity}:{entity_id}:{competition_season_id}"


def rollup_career_key(entity: str, entity_id: uuid.UUID) -> str:
    return f"{ROLLUP_CAREER_TASK}:{entity}:{entity_id}"


def _job_id(job: Job) -> int:
    return job.id or 0
