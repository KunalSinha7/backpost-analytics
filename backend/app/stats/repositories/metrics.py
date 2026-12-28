"""Stores additive float and compound metrics (core.metrics) beside event
counts and key stats. Season and career totals are plain sums of match totals.
"""

import uuid
from collections.abc import Callable
from typing import Literal

from sqlalchemy import text
from sqlmodel import Session

Entity = Literal["player", "team"]
Calculator = Callable[[Session, Entity, uuid.UUID], None]


def _checked(entity: Entity) -> Entity:
    if entity not in ("player", "team"):
        raise ValueError(entity)
    return entity


def _crosses_completed(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT e.{entity}_id, e.match_id, 'Crosses completed',
                   count(*)::double precision
            FROM event e
            JOIN {entity}_match_stats s
              ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
            WHERE e.match_id = :match_id
              AND e.period <> 5
              AND e.type_name = 'Pass'
              AND e.pass_cross IS TRUE
              AND e.pass_outcome IS NULL
            GROUP BY e.{entity}_id, e.match_id
            HAVING count(*) > 0
            """
        ),
        {"match_id": match_id},
    )


_CALCULATORS: tuple[Calculator, ...] = (_crosses_completed,)


def write_match(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    entity = _checked(entity)
    for calculate in _CALCULATORS:
        calculate(session, entity, match_id)


def season_sql(entity: Entity) -> str:
    entity = _checked(entity)
    return f"""
INSERT INTO {entity}_competition_season_metric (
    {entity}_id, competition_season_id, name, total
)
SELECT s.{entity}_id, s.competition_season_id, m.name, sum(m.total)
FROM {entity}_match_stats s
JOIN {entity}_match_metric m
  ON m.{entity}_id = s.{entity}_id AND m.match_id = s.match_id
WHERE s.{entity}_id = :entity_id
  AND s.competition_season_id = :competition_season_id
GROUP BY s.{entity}_id, s.competition_season_id, m.name
"""


def career_sql(entity: Entity) -> str:
    entity = _checked(entity)
    return f"""
INSERT INTO {entity}_career_metric ({entity}_id, name, total)
SELECT {entity}_id, name, sum(total)
FROM {entity}_competition_season_metric
WHERE {entity}_id = :entity_id
GROUP BY {entity}_id, name
"""
