"""Transform tasks, registered on core's procrastinate app. Only the worker
imports this module; ingestion defers them by name (JobService.enqueue_transform).

Each transform job uses its entity key as `queueing_lock` and `lock`, so two
transforms of one match never run at once; the transform also takes the
entity's advisory lock inside its transaction (app.core.locks).
"""

import psycopg
import sqlalchemy.exc
from procrastinate import RetryStrategy
from sqlmodel import Session

from app.core.db import STATSBOMB_SOURCE_KEY, engine
from app.core.models.raw_payload import RawKind
from app.core.queue import TRANSFORM_ALL_TASK, TRANSFORM_TASK, procrastinate_app
from app.core.services.job import JobService
from app.transform.canonical import SourceAdapter
from app.transform.services.match import TransformService
from app.transform.statsbomb import StatsBombAdapter

ADAPTERS: dict[str, SourceAdapter] = {STATSBOMB_SOURCE_KEY: StatsBombAdapter()}

# Database connection errors and deadlocks (an OperationalError too) only.
TRANSFORM_RETRY = RetryStrategy(
    max_attempts=5,
    exponential_wait=4,
    retry_exceptions={sqlalchemy.exc.OperationalError, psycopg.OperationalError},
)


@procrastinate_app.task(name=TRANSFORM_TASK, retry=TRANSFORM_RETRY)
def transform(source_key: str, entity: str, external_id: str) -> str | None:
    """Rebuild one match, or a competition season's catalog fields, from the
    latest raw rows. Returns the clean row's id."""
    with Session(engine) as session:
        service = TransformService(session, ADAPTERS[source_key])
        if entity == "match":
            row_id = service.transform_match(external_id)
        elif entity == "competition_season":
            row_id = service.transform_competition_season(external_id)
        else:
            raise ValueError(f"Unknown transform entity {entity!r}")
        session.commit()
    return str(row_id) if row_id else None


@procrastinate_app.task(name=TRANSFORM_ALL_TASK, lock=TRANSFORM_ALL_TASK)
def transform_all() -> dict[str, int]:
    """Enqueue a transform for every competition season and match in the raw
    layer: cutover step 2, or a rebuild after a transform change. Run it with
    `python -m app.worker --app=app.worker.app.procrastinate_app defer transform_all`.
    """
    counts: dict[str, int] = {}
    with Session(engine) as session:
        jobs = JobService(session)
        for source_key, adapter in ADAPTERS.items():
            raw = TransformService(session, adapter).raw
            for kind, entity in (
                (RawKind.COMPETITIONS, "competition_season"),
                (RawKind.MATCHES, "match"),
            ):
                external_ids = raw.external_ids(kind)
                for external_id in external_ids:
                    jobs.enqueue_transform(source_key, entity, external_id)
                counts[entity] = counts.get(entity, 0) + len(external_ids)
        session.commit()
    return counts
