"""Stores the key stats (core.key_stats) beside the event counts (#166): a
match's totals are derived from its count rows, and season and career totals
are sums, like the counts. Only non-zero totals get a row.

`entity` is "player" or "team", a table-name prefix from this module's
callers, never from input.
"""

import uuid
from collections import defaultdict
from typing import Literal

from sqlalchemy import text
from sqlmodel import Session

from app.core.key_stats import CountRow, totals

Entity = Literal["player", "team"]


def _checked(entity: Entity) -> Entity:
    # The prefix goes into SQL text: refuse anything but the two tables.
    if entity not in ("player", "team"):
        raise ValueError(entity)
    return entity


def write_match(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    """Insert the match's key stats from its count rows, just written."""
    entity = _checked(entity)
    rows = session.execute(
        text(
            f"SELECT {entity}_id, type_name, qualifier, value, count"
            f" FROM {entity}_match_event_count WHERE match_id = :match_id"
        ),
        {"match_id": match_id},
    ).tuples()
    counts: dict[uuid.UUID, list[CountRow]] = defaultdict(list)
    for entity_id, type_name, qualifier, value, count in rows:
        counts[entity_id].append((type_name, qualifier, value, count))
    values = [
        {"entity_id": entity_id, "match_id": match_id, "name": name, "total": total}
        for entity_id, entity_counts in counts.items()
        for name, total in totals(entity_counts, team=entity == "team").items()
        if total
    ]
    if values:
        session.execute(
            text(
                f"INSERT INTO {entity}_match_key_stat"
                f" ({entity}_id, match_id, name, total)"
                " VALUES (:entity_id, :match_id, :name, :total)"
            ),
            values,
        )


def season_sql(entity: Entity) -> str:
    """Re-sum one entity's season totals from its match totals."""
    entity = _checked(entity)
    return f"""
INSERT INTO {entity}_competition_season_key_stat (
    {entity}_id, competition_season_id, name, total
)
SELECT s.{entity}_id, s.competition_season_id, k.name, sum(k.total)
FROM {entity}_match_stats s
JOIN {entity}_match_key_stat k
  ON k.{entity}_id = s.{entity}_id AND k.match_id = s.match_id
WHERE s.{entity}_id = :entity_id
  AND s.competition_season_id = :competition_season_id
GROUP BY s.{entity}_id, s.competition_season_id, k.name
"""


def career_sql(entity: Entity) -> str:
    """Re-sum one entity's career totals from its season totals."""
    entity = _checked(entity)
    return f"""
INSERT INTO {entity}_career_key_stat ({entity}_id, name, total)
SELECT {entity}_id, name, sum(total)
FROM {entity}_competition_season_key_stat
WHERE {entity}_id = :entity_id
GROUP BY {entity}_id, name
"""
