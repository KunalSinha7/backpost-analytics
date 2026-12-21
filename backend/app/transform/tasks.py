"""Transform tasks, registered on core's procrastinate app. Only the worker
imports this module; ingestion defers them by name (JobService.enqueue_transform).
"""

from app.core.queue import TRANSFORM_TASK, procrastinate_app


@procrastinate_app.task(name=TRANSFORM_TASK)
def transform(source_key: str, entity: str, external_id: str) -> None:  # noqa: ARG001
    """No-op until P3 (#130) builds the clean rows from raw_payload. Until then
    ingestion still parses into the clean tables itself, and this only drains
    the jobs it enqueues for changed payloads."""
