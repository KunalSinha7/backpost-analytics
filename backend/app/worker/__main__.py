"""`python -m app.worker`: the procrastinate CLI, with Sentry set up as in
app.main. Run the worker with
`python -m app.worker --app=app.worker.app.procrastinate_app worker`."""

import sentry_sdk
from procrastinate import cli

from app.core.config import settings

if settings.SENTRY_DSN and not settings.is_development:
    sentry_sdk.init(dsn=str(settings.SENTRY_DSN), traces_sample_rate=1.0)

cli.main()  # type: ignore[no-untyped-call]
