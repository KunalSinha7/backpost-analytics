"""StatsBomb → raw_payload (#129). Writes a payload only when its content hash
changed, and enqueues the transform for what changed in the same transaction,
so a crash leaves both or neither. Each match or competition season is its own
transaction, holding that entity's lock (app.core.locks), so a transaction
never waits for a second lock.

The clean tables are built from these rows by the transform jobs (#130).

Fetches bypass statsbombpy's 10-minute requests_cache, so a change is seen as
soon as StatsBomb publishes it. `requests_cache.disabled()` swaps the patched
`requests.Session` process-wide, so raw fetches take `_UNCACHED` first: two
overlapping swaps could otherwise put the cache back under another thread's
raw fetch and store a stale file under the new version.
"""

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import requests  # type: ignore[import-untyped]
import requests_cache
from sqlmodel import Session, select

from app.core.db import STATSBOMB_SOURCE_KEY
from app.core.locks import lock_entity
from app.core.models.data_source import DataSource
from app.core.models.raw_payload import RawKind
from app.core.services.job import JobService
from app.ingestion.exceptions.event import StatsBombFetchError
from app.ingestion.repositories.raw_payload import RawPayloadRepository

logger = logging.getLogger(__name__)

# (kind, payload, source_version)
_Payload = tuple[RawKind, Any, str | None]


def _is_stale(versions: dict[str, str | None], external_id: str, version: Any) -> bool:
    """A row is refetched when it is missing or was fetched under another
    version of the match."""
    return external_id not in versions or versions[external_id] != version


_UNCACHED = threading.Lock()


@contextmanager
def _uncached() -> Iterator[None]:
    """Fetch without statsbombpy's cache; one thread at a time (see above)."""
    with _UNCACHED, requests_cache.disabled():
        yield


class RawIngestService:
    def __init__(self, session: Session) -> None:
        self.session = session
        source = session.exec(
            select(DataSource).where(DataSource.key == STATSBOMB_SOURCE_KEY)
        ).one()
        self.raw = RawPayloadRepository(session, source.id)
        self.jobs = JobService(session)

    def sync_catalog(self) -> int:
        """Store StatsBomb's competitions list, one row per competition season,
        and enqueue transform(competition_season) for each changed row.
        Returns the number of changed rows."""
        from statsbombpy import sb  # type: ignore[import-untyped]

        with _uncached():
            competitions = sb.competitions(fmt="dict").values()
        changed = sum(
            self._store(
                "competition_season",
                f"{competition['competition_id']}:{competition['season_id']}",
                [(RawKind.COMPETITIONS, competition, None)],
            )
            for competition in competitions
        )
        logger.info("Catalog sync: %d competition seasons changed", changed)
        return changed

    def catalog(self) -> list[tuple[int, int]]:
        """(competition id, season id) of every synced competition season."""
        return sorted(
            (int(cid), int(sid))
            for cid, sid in (
                external_id.split(":")
                for external_id in self.raw.external_ids(RawKind.COMPETITIONS)
            )
        )

    def ingest_matches(self, competition_id: int, season_id: int) -> int:
        """Store a competition season's `matches` rows only. Returns the number
        of changed matches. A missing file skips the season."""
        try:
            matches = self._fetch_matches(competition_id, season_id)
        except requests.HTTPError:
            logger.warning(
                "Could not fetch matches for %s/%s", competition_id, season_id
            )
            return 0
        return sum(
            self._store("match", str(match_id), [(RawKind.MATCHES, match, None)])
            for match_id, match in matches.items()
        )

    def ingest_season(self, competition_id: int, season_id: int) -> int:
        """Store a competition season's matches, and refetch each match's
        events and lineups when its `last_updated` differs from the one they
        were fetched under (frames: `last_updated_360`, if 360 is available).
        One transaction per match. Returns the number of changed matches."""
        matches = self._fetch_matches(competition_id, season_id)
        ids = [str(m) for m in matches]
        versions = {
            kind: self.raw.source_versions(kind, ids)
            for kind in (RawKind.EVENTS, RawKind.LINEUPS, RawKind.FRAMES)
        }
        # The transaction that read `versions` would otherwise stay open while
        # the next match's files download.
        self.session.commit()

        changed = 0
        for match_id, match in matches.items():
            external_id = str(match_id)
            # Fetched before the transaction starts, so it isn't held open
            # during the downloads.
            payloads = [
                (RawKind.MATCHES, match, None),
                *self._fetch_stale(match, versions),
            ]
            changed += self._store("match", external_id, payloads)

        logger.info(
            "Raw ingest %s/%s: %d of %d matches changed",
            competition_id,
            season_id,
            changed,
            len(matches),
        )
        return changed

    def _fetch_matches(self, competition_id: int, season_id: int) -> dict[int, Any]:
        from statsbombpy import sb

        with _uncached():
            matches: dict[int, Any] = sb.matches(competition_id, season_id, fmt="dict")
        return matches

    def _fetch_stale(
        self, match: dict[str, Any], versions: dict[RawKind, dict[str, str | None]]
    ) -> list[_Payload]:
        from statsbombpy import public, sb

        match_id = match["match_id"]
        external_id = str(match_id)
        last_updated = match.get("last_updated")
        last_updated_360 = match.get("last_updated_360")
        payloads: list[_Payload] = []
        with _uncached():
            if _is_stale(versions[RawKind.EVENTS], external_id, last_updated):
                # No events fails the job (and retries it).
                try:
                    events = sb.events(match_id, fmt="dict")
                except Exception as exc:
                    raise StatsBombFetchError(match_id) from exc
                payloads.append((RawKind.EVENTS, events, last_updated))
            if _is_stale(versions[RawKind.LINEUPS], external_id, last_updated):
                lineups = self._fetch_optional(
                    RawKind.LINEUPS, match_id, sb.lineups, fmt="dict"
                )
                if lineups is not None:
                    payloads.append((RawKind.LINEUPS, lineups, last_updated))
            if match.get("match_status_360") == "available" and _is_stale(
                versions[RawKind.FRAMES], external_id, last_updated_360
            ):
                # public.frames is the provider's file (plus match_id), unlike
                # sb.frames, which keeps only some keys.
                frames = self._fetch_optional(RawKind.FRAMES, match_id, public.frames)
                if frames is not None:
                    payloads.append((RawKind.FRAMES, frames, last_updated_360))
        return payloads

    def _fetch_optional(
        self, kind: RawKind, match_id: int, fetch: Any, **kwargs: Any
    ) -> Any:
        """Lineups and frames: a missing file skips that kind for the match.
        With no row stored, the next run tries again."""
        try:
            return fetch(match_id, **kwargs)
        except requests.HTTPError:
            logger.warning("Could not fetch %s for match %s", kind, match_id)
            return None

    def _store(self, entity: str, external_id: str, payloads: list[_Payload]) -> bool:
        """Write an entity's changed rows and, if any changed, enqueue its
        transform, then commit both. Returns whether any changed."""
        # Before the upsert: a waiting transform that the enqueue collapses
        # into then can't read the raw rows until this commits.
        lock_entity(self.session, STATSBOMB_SOURCE_KEY, entity, external_id)
        written = [
            self.raw.upsert(kind, external_id, payload, source_version=version)
            for kind, payload, version in payloads
        ]
        if any(written):
            self.jobs.enqueue_transform(STATSBOMB_SOURCE_KEY, entity, external_id)
        self.session.commit()
        return any(written)
