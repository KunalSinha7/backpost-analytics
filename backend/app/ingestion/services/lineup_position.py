import logging
import uuid
from dataclasses import asdict, dataclass

from sqlalchemy import bindparam, text
from sqlmodel import Session, col, exists, select

from app.core.models.lineup import Lineup
from app.core.models.lineup_position import LineupPosition
from app.core.models.position import Position
from app.ingestion.services.resolver import EntityResolver, normalize_external_id

logger = logging.getLogger(__name__)


def parse_clock(value: str | None) -> int | None:
    """Parse a "MM:SS" match clock into seconds from kick-off.

    Minutes are elapsed match time, not a wall clock, so they run past 60
    ("69:35") and must not be treated as an hours/minutes pair.
    """
    if value is None:
        return None
    parts = value.split(":")
    if len(parts) != 2:
        raise ValueError(f"unrecognised match clock {value!r}")
    minutes, seconds = parts
    return int(minutes) * 60 + int(seconds)


@dataclass
class LineupPositionReport:
    stints_created: int = 0
    lineups_processed: int = 0
    resolved_to_final_whistle: int = 0
    skipped_unknown_position: int = 0
    skipped_unparsable_clock: int = 0
    matches_without_events: int = 0

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


class LineupPositionService:
    """Flattens `lineup.raw['positions']` into `lineup_position` stints.

    A step of lineup ingest: `LineupService` calls `populate_for_matches` once
    a competition's lineups are committed. Reads only the database. Idempotent:
    lineups that already have stints are skipped, so re-running an ingest fills
    in matches whose lineups were stored before their stints were.
    """

    def __init__(self, session: Session) -> None:
        self.session = session

    def _match_end_seconds(self, match_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """Last observed second of each match, from its own events.

        What an open-ended stint resolves to. Assuming a flat 90 minutes would
        be wrong for every match, and per-90 rates are sensitive to it.
        """
        rows = self.session.execute(
            text(
                "SELECT match_id, max(minute * 60 + second) AS end_seconds "
                "FROM event WHERE match_id IN :match_ids GROUP BY match_id"
            ).bindparams(bindparam("match_ids", expanding=True)),
            {"match_ids": match_ids},
        ).all()
        return {row[0]: int(row[1] or 0) for row in rows}

    def _positions_by_external_id(self) -> dict[str, uuid.UUID]:
        return {p.external_id: p.id for p in self.session.exec(select(Position)).all()}

    def _build_positions(self, match_ids: list[uuid.UUID]) -> None:
        """Add any position these lineups use to the `position` vocabulary.

        Lineups are the only source of numeric position ids: the event feed is
        flattened before storage and keeps the position name alone.
        """
        resolver = EntityResolver(self.session)
        rows = self.session.execute(
            text(
                """
                SELECT DISTINCT p->>'position_id' AS ext, p->>'position' AS name
                FROM lineup l, jsonb_array_elements((l.raw->'positions')::jsonb) p
                WHERE l.match_id IN :match_ids AND p->>'position_id' IS NOT NULL
                """
            ).bindparams(bindparam("match_ids", expanding=True)),
            {"match_ids": match_ids},
        ).all()
        for ext, name in rows:
            resolver.resolve_position(ext, name)

    def populate_for_matches(self, match_ids: list[uuid.UUID]) -> LineupPositionReport:
        report = LineupPositionReport()
        if not match_ids:
            return report

        # A match's last event is what an open-ended stint ends at. Without
        # events that end is unknown, and stints written now would be frozen
        # at zero minutes, so such matches wait for a later ingest.
        match_end = self._match_end_seconds(match_ids)
        report.matches_without_events = len(set(match_ids) - match_end.keys())
        match_ids = list(match_end)
        if not match_ids:
            return report

        self._build_positions(match_ids)
        positions = self._positions_by_external_id()

        has_stints = exists().where(col(LineupPosition.lineup_id) == col(Lineup.id))
        lineups = self.session.exec(
            select(Lineup).where(
                col(Lineup.match_id).in_(match_ids),
                Lineup.raw != None,  # noqa: E711
                ~has_stints,
            )
        ).all()

        batch: list[LineupPosition] = []
        for lineup in lineups:
            stints = (lineup.raw or {}).get("positions") or []
            if not stints:
                continue
            report.lineups_processed += 1

            for stint in stints:
                position_id = positions.get(
                    normalize_external_id(stint.get("position_id")) or ""
                )
                if position_id is None:
                    report.skipped_unknown_position += 1
                    continue

                from_seconds = parse_clock(stint.get("from"))
                if from_seconds is None:
                    # Counted separately from an unknown position so the report
                    # names the actual defect.
                    report.skipped_unparsable_clock += 1
                    continue

                to_seconds = parse_clock(stint.get("to"))
                if to_seconds is None:
                    # A null `to` means the player was still on at the final
                    # whistle.
                    to_seconds = match_end[lineup.match_id]
                    report.resolved_to_final_whistle += 1

                batch.append(
                    LineupPosition(
                        lineup_id=lineup.id,
                        position_id=position_id,
                        from_period=int(stint.get("from_period") or 1),
                        to_period=int(
                            stint.get("to_period") or stint.get("from_period") or 1
                        ),
                        from_seconds=from_seconds,
                        to_seconds=max(to_seconds, from_seconds),
                        start_reason=str(stint.get("start_reason") or "")[:100],
                        end_reason=str(stint.get("end_reason") or "")[:100],
                    )
                )

        self.session.add_all(batch)
        report.stints_created = len(batch)
        self.session.commit()
        logger.info("Lineup positions: %s", report.as_dict())
        return report
