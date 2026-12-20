import logging
from pathlib import Path
from typing import TYPE_CHECKING

import sentry_sdk
from fastapi import FastAPI
from sentry_sdk.integrations.logging import LoggingIntegration

if TYPE_CHECKING:
    from sentry_sdk._types import DataCollectionUserOptions
from fastapi.routing import APIRoute
from starlette.middleware.cors import CORSMiddleware

from app.api.main import api_router
from app.core.config import settings

FRONTEND_DIR = Path(__file__).parent / "frontend"


def custom_generate_unique_id(route: APIRoute) -> str:
    return f"{route.tags[0]}-{route.name}"


# Patterns scrubbed from headers and query params, besides sentry-sdk's
# built-in sensitive terms (auth, token, secret, password, key, session...).
# Taken from the SDK's migration guide for restoring send_default_pii=False.
_PII_TERMS = ["forwarded", "-ip", "remote-", "via", "-user"]

# sentry-sdk 3 collects user info, HTTP bodies, cookies, local variables and
# SQL parameters by default. Opt out of all of it; we only want errors,
# stack traces and performance spans (#106).
SENTRY_DATA_COLLECTION: DataCollectionUserOptions = {
    "user_info": False,
    "cookies": {"mode": "off", "terms": []},
    "http_headers": {"request": {"mode": "denylist", "terms": _PII_TERMS}},
    "http_bodies": [],
    "url_query_params": {"mode": "denylist", "terms": _PII_TERMS},
    "graphql": {"document": False, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}

if settings.SENTRY_DSN and not settings.is_development:
    sentry_sdk.init(
        dsn=str(settings.SENTRY_DSN),
        traces_sample_rate=1.0,
        data_collection=SENTRY_DATA_COLLECTION,
        # 3.x stopped turning ERROR logs into Sentry issues by default.
        integrations=[LoggingIntegration(event_level=logging.ERROR)],
    )

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    generate_unique_id_function=custom_generate_unique_id,
)

# Set all CORS enabled origins
if settings.all_cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.all_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(api_router, prefix=settings.API_V1_STR)

if FRONTEND_DIR.exists():
    app.frontend("/", directory=FRONTEND_DIR)
