from typing import Any

from fastapi import APIRouter, HTTPException, Path, Query
from procrastinate.jobs import Status

from app.api.deps import SessionDep, SuperuserDep
from app.core.models.job import JobPublic, JobsPublic, JobStats
from app.core.services.job import JobService

router = APIRouter(prefix="/jobs", tags=["soccer"])


@router.get("/", response_model=JobsPublic, operation_id="readJobs")
def read_jobs(
    session: SessionDep,
    _current_user: SuperuserDep,
    status: Status | None = None,
    task_name: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
) -> Any:
    """Jobs, newest first."""
    jobs, count = JobService(session).list_jobs(
        status=status, task_name=task_name, skip=skip, limit=limit
    )
    return JobsPublic(data=jobs, count=count)


# Declared before /{job_id} so "stats" isn't parsed as a job id.
@router.get("/stats", response_model=JobStats, operation_id="readJobStats")
def read_job_stats(session: SessionDep, _current_user: SuperuserDep) -> Any:
    """Job counts per status."""
    return JobService(session).stats()


@router.get("/{job_id}", response_model=JobPublic, operation_id="readJob")
def read_job(
    session: SessionDep,
    _current_user: SuperuserDep,
    job_id: int = Path(ge=1, le=2**63 - 1),
) -> Any:
    job = JobService(session).get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job
