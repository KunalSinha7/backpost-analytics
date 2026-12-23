"""The match itself and its match-owned rows (events, lineups, frames,
formations, and the rows that hang off them)."""

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import bindparam, delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, SQLModel

from app.core.models.event import Event
from app.core.models.event_relation import EventRelation
from app.core.models.frame360 import Frame360
from app.core.models.lineup import Lineup
from app.core.models.lineup_position import LineupPosition
from app.core.models.match import SoccerMatch
from app.core.models.match_formation import MatchFormation, MatchFormationSlot
from app.core.models.shot_freeze_frame import ShotFreezeFrame
from app.transform.repositories import sql_table


@dataclass
class MatchRows:
    """A match's match-owned rows, as column dicts. `events`, `lineups` and
    `frames` are None when that payload wasn't fetched; the other lists hang
    off one of them."""

    events: list[dict[str, Any]] | None = None
    # (event id, key pass event id, assisted shot event id)
    event_links: list[tuple[uuid.UUID, uuid.UUID | None, uuid.UUID | None]] = field(
        default_factory=list
    )
    event_relations: list[dict[str, Any]] = field(default_factory=list)
    formations: list[dict[str, Any]] = field(default_factory=list)
    formation_slots: list[dict[str, Any]] = field(default_factory=list)
    freeze_frames: list[dict[str, Any]] = field(default_factory=list)
    # Without event_id: replace_rows links frames to their events.
    frames: list[dict[str, Any]] | None = None
    lineups: list[dict[str, Any]] | None = None
    lineup_positions: list[dict[str, Any]] = field(default_factory=list)


# A penalty shootout's events carry match-clock minutes past extra time
# (120-128), but they aren't playing time, so they never end a stint.
SHOOTOUT = 5


class MatchRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def upsert(self, row: dict[str, Any]) -> uuid.UUID:
        """Insert or update the match on (source_id, external_id); an existing
        row keeps its id."""
        new = insert(sql_table(SoccerMatch)).values(row)
        match_id: uuid.UUID = self.session.execute(
            new.on_conflict_do_update(
                index_elements=["source_id", "external_id"],
                set_={
                    c: new.excluded[c]
                    for c in row
                    if c not in {"id", "source_id", "external_id"}
                },
            ).returning(new.table.c.id)
        ).scalar_one()
        return match_id

    def replace_rows(self, match_id: uuid.UUID, rows: MatchRows) -> None:
        """Replace the match's rows of each kind that `rows` has; a kind that
        is None keeps its rows. Relations, formations and shot freeze frames
        belong to the events, and stints to the lineups: they're deleted with
        them (ON DELETE CASCADE)."""
        replaced: list[type[SQLModel]] = []
        if rows.frames is not None:
            replaced.append(Frame360)
        if rows.lineups is not None:
            replaced.append(Lineup)
        if rows.events is not None:
            replaced += [MatchFormation, Event]
        for model in replaced:
            table = sql_table(model)
            self.session.execute(delete(table).where(table.c.match_id == match_id))

        inserts: list[tuple[type[SQLModel], list[dict[str, Any]]]] = [
            (Event, rows.events or []),
            (EventRelation, rows.event_relations),
            (MatchFormation, rows.formations),
            (MatchFormationSlot, rows.formation_slots),
            (ShotFreezeFrame, rows.freeze_frames),
            (Frame360, rows.frames or []),
            (Lineup, rows.lineups or []),
            (LineupPosition, rows.lineup_positions),
        ]
        for owned, owned_rows in inserts:
            if owned_rows:
                self.session.execute(insert(sql_table(owned)), owned_rows)
            if owned is Event and rows.event_links:
                # After every event exists: links point both ways in time,
                # and the insert above may run in several batches.
                self._link_events(rows.event_links)
        if rows.events is not None or rows.frames is not None:
            self._link_frames(match_id)

    def last_event(self, match_id: uuid.UUID) -> tuple[int, int] | None:
        """Match time and period of the match's last clean event outside a
        shootout, None without events."""
        event = sql_table(Event)
        seconds = event.c.minute * 60 + event.c.second
        row = self.session.execute(
            select(seconds, event.c.period)
            .where(event.c.match_id == match_id, event.c.period != SHOOTOUT)
            .order_by(seconds.desc(), event.c.period.desc())
            .limit(1)
        ).first()
        return None if row is None else (int(row[0]), int(row[1]))

    def _link_frames(self, match_id: uuid.UUID) -> None:
        """Point the match's unlinked frames at their events. Either side may
        be the one just replaced."""
        event, frame = sql_table(Event), sql_table(Frame360)
        self.session.execute(
            update(frame)
            .where(
                frame.c.match_id == match_id,
                frame.c.event_id.is_(None),
                event.c.match_id == match_id,
                event.c.statsbomb_id == frame.c.event_statsbomb_id,
            )
            .values(event_id=event.c.id)
        )

    def _link_events(
        self, links: list[tuple[uuid.UUID, uuid.UUID | None, uuid.UUID | None]]
    ) -> None:
        event = sql_table(Event)
        self.session.execute(
            update(event)
            .where(event.c.id == bindparam("event_id"))
            .values(
                key_pass_event_id=bindparam("key_pass"),
                assisted_shot_event_id=bindparam("assisted_shot"),
            ),
            [{"event_id": e, "key_pass": k, "assisted_shot": a} for e, k, a in links],
        )
