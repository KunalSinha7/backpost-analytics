import uuid
from collections.abc import Callable
from typing import Literal

from sqlalchemy.orm import Session

from app.stats.calculators import (
    defending,
    event_counts,
    finishing,
    goalkeeping,
    possession,
    progression,
)

Entity = Literal["player", "team"]
Calculator = Callable[[Session, Entity, uuid.UUID], None]

CALCULATORS: tuple[Calculator, ...] = (
    *progression.CALCULATORS,
    *finishing.CALCULATORS,
    *possession.CALCULATORS,
    *defending.CALCULATORS,
    *goalkeeping.CALCULATORS,
)


def write_match(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    if entity not in ("player", "team"):
        raise ValueError(entity)
    event_counts.write_match(session, entity, match_id)
    for calculate in CALCULATORS:
        calculate(session, entity, match_id)
