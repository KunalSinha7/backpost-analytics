"""The worker's procrastinate app: core's app with every module's tasks
registered. A composition root like app.main, so it may import the modules.
Run the worker with
`python -m app.worker --app=app.worker.app.procrastinate_app worker`."""

import app.ingestion.tasks  # noqa: F401  (registers the ingest tasks)
import app.stats.tasks  # noqa: F401  (registers the stats tasks)
import app.transform.tasks  # noqa: F401  (registers the transform tasks)
from app.core.queue import procrastinate_app

__all__ = ["procrastinate_app"]
