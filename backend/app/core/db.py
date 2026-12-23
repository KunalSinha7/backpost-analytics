from sqlmodel import Session, create_engine, select

from app.core.config import settings
from app.core.models import User, UserCreate

# The unused imports below are load-bearing. Model relationships use string
# forward references to avoid circular imports, and SQLAlchemy can only resolve
# those names for classes that have been imported. Importing them here — the
# one module every entry point reaches — keeps standalone scripts working, not
# just the app, whose routes happen to import everything anyway.
from app.core.models.competition import (  # noqa: F401
    Competition,
    CompetitionSeason,
    Season,
)
from app.core.models.competition_stage import CompetitionStage  # noqa: F401
from app.core.models.data_source import DataSource
from app.core.models.event import Event  # noqa: F401
from app.core.models.frame360 import Frame360  # noqa: F401
from app.core.models.lineup import Lineup  # noqa: F401
from app.core.models.lineup_position import LineupPosition  # noqa: F401
from app.core.models.manager import Manager  # noqa: F401
from app.core.models.match import SoccerMatch  # noqa: F401
from app.core.models.match_formation import (  # noqa: F401
    MatchFormation,
    MatchFormationSlot,
)
from app.core.models.player import Player  # noqa: F401
from app.core.models.player_stats import PlayerMatchStats  # noqa: F401
from app.core.models.position import Position  # noqa: F401
from app.core.models.raw_payload import RawPayload  # noqa: F401
from app.core.models.referee import Referee  # noqa: F401
from app.core.models.shot_freeze_frame import ShotFreezeFrame  # noqa: F401
from app.core.models.stadium import Stadium  # noqa: F401
from app.core.models.team import Team, TeamAlias  # noqa: F401
from app.core.models.team_stats import TeamMatchStats  # noqa: F401
from app.core.users import create_user

engine = create_engine(str(settings.DATABASE_URL or settings.SQLALCHEMY_DATABASE_URI))

STATSBOMB_SOURCE_KEY = "statsbomb"


def init_db(session: Session) -> None:
    # Tables should be created with Alembic migrations
    # But if you don't want to use migrations, create
    # the tables un-commenting the next lines
    # from sqlmodel import SQLModel

    # This works because the models are already imported and registered from app.core.models
    # SQLModel.metadata.create_all(engine)

    user = session.exec(
        select(User).where(User.email == settings.FIRST_SUPERUSER)
    ).first()
    if not user:
        user_in = UserCreate(
            email=settings.FIRST_SUPERUSER,
            password=settings.FIRST_SUPERUSER_PASSWORD,
            is_superuser=True,
        )
        user = create_user(session=session, user_create=user_in)

    source = session.exec(
        select(DataSource).where(DataSource.key == STATSBOMB_SOURCE_KEY)
    ).first()
    if not source:
        session.add(DataSource(key=STATSBOMB_SOURCE_KEY, name="StatsBomb"))
        session.commit()
