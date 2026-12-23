import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
assert config.config_file_name is not None
fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
# target_metadata = None

from app.core.models import SQLModel  # noqa
from app.core.config import settings  # noqa
from app.core.models.competition import Competition, CompetitionSeason, Season  # noqa
from app.core.models.competition_stage import CompetitionStage  # noqa
from app.core.models.data_source import DataSource  # noqa
from app.core.models.manager import Manager  # noqa
from app.core.models.match import SoccerMatch  # noqa
from app.core.models.event import Event  # noqa
from app.core.models.event_relation import EventRelation  # noqa
from app.core.models.lineup import Lineup  # noqa
from app.core.models.lineup_position import LineupPosition  # noqa
from app.core.models.frame360 import Frame360  # noqa
from app.core.models.player import Player  # noqa
from app.core.models.player_stats import PlayerMatchStats  # noqa
from app.core.models.position import Position  # noqa
from app.core.models.referee import Referee  # noqa
from app.core.models.stadium import Stadium  # noqa
from app.core.models.team import Team, TeamAlias  # noqa
from app.core.models.team_stats import TeamMatchStats  # noqa
from app.core.models.match_formation import MatchFormation, MatchFormationSlot  # noqa
from app.core.models.shot_freeze_frame import ShotFreezeFrame  # noqa
from app.core.models.job import JobError  # noqa
from app.core.models.raw_payload import RawPayload  # noqa

target_metadata = SQLModel.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def include_object(object, name, type_, reflected, compare_to):
    # procrastinate's schema comes from its own Alembic branch
    # (procrastinate.contrib.alembic), and models/job.py declares a
    # procrastinate_jobs stub only for JobError's FK: autogenerate must not
    # touch either. (Not include_name: job_error's reflected FK needs the table.)
    return not (name or "").startswith("procrastinate_")


def get_url():
    return str(settings.DATABASE_URL or settings.SQLALCHEMY_DATABASE_URI)


def run_migrations_offline():
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    configuration = config.get_section(config.config_ini_section)
    assert configuration is not None
    configuration["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_object=include_object,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
