import uuid
from typing import Literal

from sqlmodel import Session

from app.stats import calculators

Entity = Literal["player", "team"]


def _checked(entity: Entity) -> Entity:
    if entity not in ("player", "team"):
        raise ValueError(entity)
    return entity


def write_match(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    calculators.write_match(session, _checked(entity), match_id)


def season_sql(entity: Entity) -> str:
    entity = _checked(entity)
    return f"""
INSERT INTO {entity}_competition_season_stat_value (
    {entity}_id, competition_season_id, stat_key, total
)
SELECT s.{entity}_id, s.competition_season_id, sv.stat_key, sum(sv.total)
FROM {entity}_match_stats s
JOIN {entity}_match_stat_value sv
  ON sv.{entity}_id = s.{entity}_id AND sv.match_id = s.match_id
WHERE s.{entity}_id = :entity_id
  AND s.competition_season_id = :competition_season_id
GROUP BY s.{entity}_id, s.competition_season_id, sv.stat_key
"""


def career_sql(entity: Entity) -> str:
    entity = _checked(entity)
    return f"""
INSERT INTO {entity}_career_stat_value ({entity}_id, stat_key, total)
SELECT {entity}_id, stat_key, sum(total)
FROM {entity}_competition_season_stat_value
WHERE {entity}_id = :entity_id
GROUP BY {entity}_id, stat_key
"""
