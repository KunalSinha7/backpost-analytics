"""Clean → calculated, with change propagation (#131). See "Work queue and
change propagation" and "Concurrency" in docs/data-architecture.md.

`rebuild_match` replaces one match's per-match rows and enqueues a
`rollup(entity, competition season)` for each entity it affected, the ones in
the old rows as well as the new. `rollup` re-sums one season row from the
per-match rows and enqueues `rollup_career(entity)`, which re-sums the career
row from the season rows. Nothing is committed here: the caller commits, so
the rows and the jobs they enqueue commit together.

Locks, always taken in this order: the match (exclusive, as in transform),
then rollup keys, then career keys. A job holds the next job's key shared
while it writes and enqueues, and that job takes it exclusive before reading.
Otherwise an enqueue can collapse into a waiting job that then starts before
the writer commits, and misses its rows.
"""

import logging
import uuid
from typing import Protocol

from sqlmodel import Session, select

from app.core.locks import lock_entity, lock_keys
from app.core.models.data_source import DataSource
from app.core.models.match import SoccerMatch
from app.core.services.job import JobService, rollup_career_key, rollup_key
from app.stats.repositories.player import PlayerStatsRepository
from app.stats.repositories.team import TeamStatsRepository

logger = logging.getLogger(__name__)

Key = tuple[uuid.UUID, uuid.UUID]


class EntityStats(Protocol):
    """One entity kind's tables: match rows, season sums, career sums.
    Players (#131) and teams (#132) implement it."""

    entity: str

    def stored_keys(self, match_id: uuid.UUID) -> set[Key]: ...
    def clean_keys(self, match_id: uuid.UUID) -> set[Key]: ...
    def replace_match(self, match_id: uuid.UUID) -> None: ...
    def rollup(
        self, entity_id: uuid.UUID, competition_season_id: uuid.UUID
    ) -> None: ...
    def rollup_career(self, entity_id: uuid.UUID) -> None: ...
    def season_keys(self) -> set[Key]: ...
    def career_keys(self) -> set[uuid.UUID]: ...


class StatsService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.jobs = JobService(session)
        repositories: list[EntityStats] = [
            PlayerStatsRepository(session),
            TeamStatsRepository(session),
        ]
        self.entities = {repo.entity: repo for repo in repositories}

    def rebuild_match(self, match_id: uuid.UUID) -> int:
        """Rebuild the match's per-match rows and enqueue the rollups they
        affect. Returns how many rollups were enqueued."""
        match = self.session.get(SoccerMatch, match_id)
        if match is None:
            # The stats tables' foreign keys are RESTRICT, so a match that's
            # gone has no stats rows to remove.
            logger.warning("Match %s not found; no stats to rebuild", match_id)
            return 0
        source = self.session.get(DataSource, match.source_id)
        assert source is not None
        lock_entity(self.session, source.key, "match", match.external_id)

        affected = {
            (entity, entity_id, season_id)
            for entity, repo in self.entities.items()
            for entity_id, season_id in repo.stored_keys(match_id)
            | repo.clean_keys(match_id)
        }
        lock_keys(self.session, (rollup_key(*key) for key in affected), shared=True)
        for repo in self.entities.values():
            repo.replace_match(match_id)
        for key in sorted(affected):
            self.jobs.enqueue_rollup(*key)
        return len(affected)

    def enqueue_all(self) -> dict[str, int]:
        """A full rebuild: `stats` for every clean match (their rollups follow,
        as in the incremental path), plus a rollup for every existing season
        and career row, so rows with nothing left below them are deleted."""
        match_ids = self.session.exec(select(SoccerMatch.id)).all()
        for match_id in match_ids:
            self.jobs.enqueue_stats(match_id)
        counts = {"stats": len(match_ids), "rollup": 0, "rollup_career": 0}
        for entity, repo in self.entities.items():
            for entity_id, season_id in sorted(repo.season_keys()):
                self.jobs.enqueue_rollup(entity, entity_id, season_id)
                counts["rollup"] += 1
            for entity_id in sorted(repo.career_keys()):
                self.jobs.enqueue_rollup_career(entity, entity_id)
                counts["rollup_career"] += 1
        return counts

    def rollup(
        self, entity: str, entity_id: uuid.UUID, competition_season_id: uuid.UUID
    ) -> None:
        repo = self._entity(entity)
        lock_keys(self.session, [rollup_key(entity, entity_id, competition_season_id)])
        lock_keys(self.session, [rollup_career_key(entity, entity_id)], shared=True)
        repo.rollup(entity_id, competition_season_id)
        self.jobs.enqueue_rollup_career(entity, entity_id)

    def rollup_career(self, entity: str, entity_id: uuid.UUID) -> None:
        repo = self._entity(entity)
        lock_keys(self.session, [rollup_career_key(entity, entity_id)])
        repo.rollup_career(entity_id)

    def _entity(self, entity: str) -> EntityStats:
        if entity not in self.entities:
            raise ValueError(f"Unknown stats entity {entity!r}")
        return self.entities[entity]
