"""Per-entity advisory locks, shared by the pipeline modules (#130).

Ingestion holds an entity's lock while it writes that entity's raw row and
enqueues the transform, and the transform holds it while it reads the raw row.
Without it, an ingest's enqueue can be collapsed into a waiting transform that
then starts before the ingest commits and reads the old row; the stored hash
matches from then on, so nothing would ever enqueue the match again. The stats
jobs (#131) apply the same rule to their rollups (app.stats.services.stats).

procrastinate's own job locks don't cover this: they're per task, and are held
by job status, not by a transaction (see Concurrency in
docs/data-architecture.md).
"""

from collections.abc import Iterable

from sqlalchemy import func, select
from sqlmodel import Session


def lock_entity(
    session: Session,
    source_key: str,
    entity: str,
    external_id: str,
    *,
    shared: bool = False,
) -> None:
    """Wait for, then hold, the lock on e.g. ("statsbomb", "match", "3788741")
    until this transaction ends. `shared` holders only exclude exclusive ones.

    To avoid deadlocks, a transaction takes at most one match lock, and takes
    it before a competition season's."""
    lock_keys(session, [f"{entity}:{source_key}:{external_id}"], shared=shared)


def lock_keys(session: Session, keys: Iterable[str], *, shared: bool = False) -> None:
    """Wait for, then hold, the lock on each key until this transaction ends,
    in sorted order so two transactions locking overlapping sets can't
    deadlock. The stats jobs lock their rollup keys this way (#131)."""
    lock = func.pg_advisory_xact_lock_shared if shared else func.pg_advisory_xact_lock
    connection = session.connection()
    for key in sorted(set(keys)):
        connection.execute(select(lock(func.hashtextextended(key, 0))))
