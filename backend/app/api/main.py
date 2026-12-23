from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.api.routes import (
    competition,
    event,
    frame360,
    job,
    lineup,
    login,
    match,
    player,
    private,
    team,
    users,
    utils,
)
from app.core.config import settings

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(users.router)
api_router.include_router(utils.router)

# Every soccer endpoint requires a logged-in user (#51). Ingest routes layer
# SuperuserDep on top of this, so they stay superuser-only.
soccer_router = APIRouter(prefix="/soccer", dependencies=[Depends(get_current_user)])
soccer_router.include_router(competition.router)
soccer_router.include_router(match.router)
soccer_router.include_router(event.router)
soccer_router.include_router(lineup.router)
soccer_router.include_router(frame360.router)
soccer_router.include_router(player.router)
soccer_router.include_router(team.router)
soccer_router.include_router(job.router)
api_router.include_router(soccer_router)

if settings.is_development:
    api_router.include_router(private.router)
