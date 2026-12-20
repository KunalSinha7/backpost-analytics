"""The procrastinate app: the API defers jobs and reads their status through it,
and the worker (`python -m app.worker ... worker`) runs them."""

import logging
import traceback
from typing import Any

from procrastinate import App, JobContext, PsycopgConnector
from procrastinate.middleware import SyncCallNext
from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.models.job import JobError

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
    import_paths=["app.worker.tasks"],
    worker_defaults={"task_middleware": [record_job_error]},
)
