import uuid
from typing import Any

from sqlmodel import Session, col, func, select

from app.api.repositories.ordering import sort_clauses
from app.api.sorting import EventSort, SortOrder
from app.core.models.event import Event
from app.core.models.player import Player
from app.core.models.team import Team, TeamAlias


class EventRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _team_ids_for_name(self, name: str) -> list[uuid.UUID]:
        """Every team id a display name could refer to, canonical or alias.

        Callers filter by a name chosen from a dropdown, which may be spelled
        the way any one feed spells it. Going through `team_alias` means any
        known spelling finds the team.
        """
        ids = set(self.session.exec(select(Team.id).where(Team.name == name)).all())
        ids |= set(
            self.session.exec(
                select(TeamAlias.team_id).where(TeamAlias.name == name)
            ).all()
        )
        return list(ids)

    def _player_ids_for_name(self, name: str) -> list[uuid.UUID]:
        return list(
            self.session.exec(select(Player.id).where(Player.name == name)).all()
        )

    def list_by_match(
        self,
        match_id: uuid.UUID,
        skip: int = 0,
        limit: int = 100,
        type_name: str | None = None,
        team: str | None = None,
        period: int | None = None,
        player: str | None = None,
        possession: int | None = None,
        team_id: uuid.UUID | None = None,
        sort: EventSort | None = None,
        order: SortOrder | None = None,
    ) -> tuple[list[Event], int, dict[uuid.UUID, str]]:
        count_stmt = (
            select(func.count()).select_from(Event).where(Event.match_id == match_id)
        )
        stmt = select(Event).where(Event.match_id == match_id)

        def both(clause: Any) -> None:
            nonlocal stmt, count_stmt
            stmt = stmt.where(clause)
            count_stmt = count_stmt.where(clause)

        if type_name is not None:
            both(Event.type_name == type_name)
        if team_id is not None:
            both(Event.team_id == team_id)
        if team is not None:
            # An unresolvable name yields `in_([])`, which matches nothing.
            both(col(Event.team_id).in_(self._team_ids_for_name(team)))
        if period is not None:
            both(Event.period == period)
        if player is not None:
            both(col(Event.player_id).in_(self._player_ids_for_name(player)))
        if possession is not None:
            both(Event.possession == possession)

        count = self.session.exec(count_stmt).one()
        index = col(Event.index)
        order_by = sort_clauses(
            {
                "index": index,
                "period": col(Event.period),
                # Stoppage time overlaps the next period's minutes; the index
                # is the match's own chronology.
                "time": index,
                "possession": col(Event.possession),
                "play_pattern_name": col(Event.play_pattern_name),
                "type_name": col(Event.type_name),
                "duration": col(Event.duration),
            },
            sort,
            order,
            default=[index],
            tiebreakers=[index, col(Event.id)],
        )
        events = list(
            self.session.exec(stmt.order_by(*order_by).offset(skip).limit(limit)).all()
        )
        return events, count, self._name_map(events)

    def list_by_player_in_match(
        self, player_id: uuid.UUID, match_id: uuid.UUID
    ) -> tuple[list[Event], dict[uuid.UUID, str]]:
        """Every event of one player in one match, in match order."""
        events = list(
            self.session.exec(
                select(Event)
                .where(Event.match_id == match_id, Event.player_id == player_id)
                .order_by(col(Event.index))
            ).all()
        )
        return events, self._name_map(events)

    def get_by_id(self, match_id: uuid.UUID, event_id: uuid.UUID) -> Event | None:
        return self.session.exec(
            select(Event).where(Event.match_id == match_id, Event.id == event_id)
        ).first()

    def list_index_window(
        self, match_id: uuid.UUID, min_index: int, max_index: int
    ) -> tuple[list[Event], dict[uuid.UUID, str]]:
        events = list(
            self.session.exec(
                select(Event)
                .where(
                    Event.match_id == match_id,
                    Event.index >= min_index,
                    Event.index <= max_index,
                )
                .order_by(col(Event.index), col(Event.id))
            ).all()
        )
        return events, self._name_map(events)

    def count_spatial_by_possession(self, match_id: uuid.UUID, possession: int) -> int:
        return self.session.exec(
            select(func.count())
            .select_from(Event)
            .where(
                Event.match_id == match_id,
                Event.possession == possession,
                (
                    col(Event.location_x).is_not(None)
                    & col(Event.location_y).is_not(None)
                )
                | (
                    col(Event.ball_location_x).is_not(None)
                    & col(Event.ball_location_y).is_not(None)
                ),
            )
        ).one()

    def _name_map(self, events: list[Event]) -> dict[uuid.UUID, str]:
        """One id -> name lookup covering every entity the page references.

        Two queries rather than ORM relationships: events are fetched in
        batches of up to 10,000, and four relationship traversals per row would
        mean tens of thousands of lazy loads for a single response.
        """
        team_ids = {e.team_id for e in events} | {
            e.possession_team_id for e in events if e.possession_team_id
        }
        player_ids = {e.player_id for e in events if e.player_id} | {
            e.pass_recipient_id for e in events if e.pass_recipient_id
        }

        names: dict[uuid.UUID, str] = {}
        if team_ids:
            for tid, name in self.session.exec(
                select(Team.id, Team.name).where(col(Team.id).in_(team_ids))
            ).all():
                names[tid] = name
        if player_ids:
            for pid, name in self.session.exec(
                select(Player.id, Player.name).where(col(Player.id).in_(player_ids))
            ).all():
                names[pid] = name
        return names
