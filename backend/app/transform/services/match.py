"""Raw → clean, one match per transaction (#130). See "Transform unit of
work" in docs/data-architecture.md.

`transform_match` locks the match, reads its latest raw rows, resolves the
shared entities they mention, upserts the match, replaces its match-owned rows
(only of the kinds that have a raw row: a missing one means "not fetched") and
enqueues `stats(match)`. Nothing is committed here: the caller commits, so
the rows and the stats job commit together.
"""

import logging
import uuid
from datetime import datetime
from typing import Any

from sqlmodel import Session, select

from app.core.locks import lock_entity
from app.core.models.competition_stage import CompetitionStage
from app.core.models.data_source import DataSource
from app.core.models.manager import Manager
from app.core.models.player import Player
from app.core.models.position import Position
from app.core.models.raw_payload import RawKind
from app.core.models.referee import Referee
from app.core.models.stadium import Stadium
from app.core.models.team import Team
from app.core.services.job import JobService
from app.transform.canonical import EntityRef, MatchData, SourceAdapter
from app.transform.ids import stable_id
from app.transform.repositories.entity import EntityRepository, SourcedRef
from app.transform.repositories.match import SHOOTOUT, MatchRepository, MatchRows
from app.transform.repositories.raw_payload import RawPayloadRepository

logger = logging.getLogger(__name__)


class TransformService:
    def __init__(self, session: Session, adapter: SourceAdapter) -> None:
        self.session = session
        self.adapter = adapter
        self.source_key = adapter.source_key
        source = session.exec(
            select(DataSource).where(DataSource.key == adapter.source_key)
        ).one()
        self.raw = RawPayloadRepository(session, source.id)
        self.entities = EntityRepository(session, source.id, adapter.source_key)
        self.matches = MatchRepository(session)
        self.jobs = JobService(session)

    def transform_competition_season(self, external_id: str) -> uuid.UUID | None:
        """Update a competition season's catalog fields from its latest
        `competitions` row. Seasons are created by their matches' transforms,
        so one that has none yet is left alone."""
        lock_entity(self.session, self.source_key, "competition_season", external_id)
        row = self.raw.get(RawKind.COMPETITIONS, external_id)
        if row is None:
            return None
        return self.entities.competition_season(
            self.adapter.competition_season(row.payload), row.fetched_at, create=False
        )

    def transform_match(self, external_id: str) -> uuid.UUID | None:
        """Rebuild one match's clean rows. Returns the match id, or None when
        there's no `matches` raw row for it."""
        lock_entity(self.session, self.source_key, "match", external_id)
        raw = self.raw.for_match(external_id)
        if RawKind.MATCHES not in raw:
            logger.warning(
                "No matches raw row for %s; nothing to transform", external_id
            )
            return None
        data = self.adapter.match({kind: row.payload for kind, row in raw.items()})
        fetched_at = {kind: row.fetched_at for kind, row in raw.items()}

        competition_season_id = self._competition_season(data)
        ids = self._resolve_entities(data, fetched_at)
        teams, players = ids[Team], ids[Player]

        def entity_id(model: type, ref: EntityRef | None) -> uuid.UUID | None:
            return ids[model][ref.external_id] if ref else None

        match_id = self.matches.upsert(
            {
                "id": stable_id(self.source_key, "soccer_match", data.external_id),
                "source_id": self.raw.source_id,
                "external_id": data.external_id,
                "competition_season_id": competition_season_id,
                "home_team_id": teams[data.home_team.external_id],
                "away_team_id": teams[data.away_team.external_id],
                "referee_id": entity_id(Referee, data.referee),
                "stadium_id": entity_id(Stadium, data.stadium),
                "home_manager_id": entity_id(Manager, data.home_manager),
                "away_manager_id": entity_id(Manager, data.away_manager),
                "competition_stage_id": entity_id(
                    CompetitionStage, data.competition_stage
                ),
                **data.columns,
            }
        )
        rows = self._match_rows(data, match_id, teams, players, ids[Position])
        self.matches.replace_rows(match_id, rows)
        self.jobs.enqueue_stats(match_id)
        logger.info(
            "Transformed match %s: %s",
            external_id,
            ", ".join(
                f"{kind} not fetched"
                if kind_rows is None
                else f"{len(kind_rows)} {kind}"
                for kind, kind_rows in (
                    ("events", rows.events),
                    ("lineups", rows.lineups),
                    ("frames", rows.frames),
                )
            ),
        )
        return match_id

    def _competition_season(self, data: MatchData) -> uuid.UUID:
        """From the latest `competitions` row, or from the match payload's
        competition and season when the catalog hasn't been synced."""
        external_id = data.competition_season.external_id
        # Shared, so matches of one season don't wait for each other, only for
        # a catalog sync or transform replacing the row read here. Otherwise
        # that transform could find no competition season yet, and this one
        # then create it from the old row.
        lock_entity(
            self.session,
            self.source_key,
            "competition_season",
            external_id,
            shared=True,
        )
        row = self.raw.get(RawKind.COMPETITIONS, external_id)
        if row is not None:
            season = self.adapter.competition_season(row.payload)
            competition_season_id = self.entities.competition_season(
                season, row.fetched_at
            )
        else:
            competition_season_id = self.entities.competition_season(
                data.competition_season, None
            )
        assert competition_season_id is not None
        return competition_season_id

    def _resolve_entities(
        self, data: MatchData, fetched_at: dict[RawKind, datetime]
    ) -> dict[type, dict[str, uuid.UUID]]:
        """Ids of every shared entity the match mentions, by model and
        external id. Teams' attributes come from the match payload and
        players' from the lineups; other mentions only create missing rows."""
        match_at = fetched_at[RawKind.MATCHES]
        lineups_at = fetched_at.get(RawKind.LINEUPS)
        events = data.events or []
        lineups = data.lineups or []

        teams: list[SourcedRef] = [
            (data.home_team, match_at),
            (data.away_team, match_at),
        ]
        teams += [(lineup.team, None) for lineup in lineups]
        players: list[SourcedRef] = [(lineup.player, lineups_at) for lineup in lineups]
        positions: list[SourcedRef] = [
            (stint.position, None)
            for lineup in lineups
            for stint in lineup.stints
            if stint.position
        ]
        for event in events:
            teams.append((event.team, None))
            if event.possession_team:
                teams.append((event.possession_team, None))
            mentioned: list[tuple[Any, Any]] = [
                (event.player, None),
                (event.pass_recipient, None),
                *((p.player, p.position) for p in event.freeze_frame),
                *(
                    (slot[0], slot[1])
                    for slot in (event.formation.slots if event.formation else [])
                ),
            ]
            players += [(player, None) for player, _ in mentioned if player]
            positions += [(position, None) for _, position in mentioned if position]

        def sourced(ref: EntityRef | None) -> list[SourcedRef]:
            return [(ref, match_at)] if ref else []

        # This order is the lock order every transform uses.
        ids: dict[type, dict[str, uuid.UUID]] = {
            Team: self.entities.resolve(Team, teams)
        }
        self.entities.add_team_aliases(
            (ref.external_id, ids[Team][ref.external_id], ref.name) for ref, _ in teams
        )
        ids[Referee] = self.entities.resolve(Referee, sourced(data.referee))
        ids[Stadium] = self.entities.resolve(Stadium, sourced(data.stadium))
        ids[Manager] = self.entities.resolve(
            Manager, sourced(data.home_manager) + sourced(data.away_manager)
        )
        ids[CompetitionStage] = self.entities.resolve(
            CompetitionStage, sourced(data.competition_stage)
        )
        ids[Player] = self.entities.resolve(Player, players)
        ids[Position] = self.entities.resolve(Position, positions)
        return ids

    def _match_rows(
        self,
        data: MatchData,
        match_id: uuid.UUID,
        teams: dict[str, uuid.UUID],
        players: dict[str, uuid.UUID],
        positions: dict[str, uuid.UUID],
    ) -> MatchRows:
        """Match-owned rows with uuid5 ids from provider ids. Rows without an
        id of their own add their index in the source array."""
        source = self.source_key
        rows = MatchRows()

        def ref_id(
            ids: dict[str, uuid.UUID], ref: EntityRef | None
        ) -> uuid.UUID | None:
            return ids[ref.external_id] if ref else None

        events = data.events or []
        event_ids = {
            e.external_id: stable_id(source, "event", e.external_id) for e in events
        }
        event_rows: list[dict[str, Any]] = []
        for event in events:
            event_id = event_ids[event.external_id]
            team_id = teams[event.team.external_id]
            event_rows.append(
                {
                    "id": event_id,
                    "statsbomb_id": event.external_id,
                    "match_id": match_id,
                    "team_id": team_id,
                    "possession_team_id": ref_id(teams, event.possession_team)
                    or team_id,
                    "player_id": ref_id(players, event.player),
                    "pass_recipient_id": ref_id(players, event.pass_recipient),
                    **event.columns,
                }
            )
            key_pass = event_ids.get(event.key_pass_event or "")
            assisted_shot = event_ids.get(event.assisted_shot_event or "")
            if key_pass or assisted_shot:
                rows.event_links.append((event_id, key_pass, assisted_shot))
            # Related events in other matches, or missing ones, are left out.
            rows.event_relations += [
                {"event_id": event_id, "related_event_id": event_ids[related]}
                for related in sorted(set(event.related_events))
                if related in event_ids
            ]
            if event.formation:
                formation_id = stable_id(source, "match_formation", event.external_id)
                rows.formations.append(
                    {
                        "id": formation_id,
                        "match_id": match_id,
                        "team_id": team_id,
                        "event_id": event_id,
                        "formation": event.formation.formation,
                        "from_period": event.columns["period"],
                        "from_time": event.columns["timestamp"],
                    }
                )
                rows.formation_slots += [
                    {
                        "id": stable_id(
                            source, "match_formation_slot", event.external_id, i
                        ),
                        "match_formation_id": formation_id,
                        "player_id": ref_id(players, player),
                        "position_id": ref_id(positions, position),
                        "jersey_number": jersey_number,
                    }
                    for i, (player, position, jersey_number) in enumerate(
                        event.formation.slots
                    )
                ]
            rows.freeze_frames += [
                {
                    "id": stable_id(source, "shot_freeze_frame", event.external_id, i),
                    "event_id": event_id,
                    "player_id": ref_id(players, entry.player),
                    "position_id": ref_id(positions, entry.position),
                    "location_x": entry.location_x,
                    "location_y": entry.location_y,
                    "is_teammate": entry.is_teammate,
                    "is_keeper": entry.is_keeper,
                }
                for i, entry in enumerate(event.freeze_frame)
            ]

        frame_rows: list[dict[str, Any]] = []
        seen_frames: set[str] = set()
        for frame in data.frames or []:
            if frame.event_external_id in seen_frames:
                continue
            seen_frames.add(frame.event_external_id)
            frame_rows.append(
                {
                    "id": stable_id(
                        source, "frame360", data.external_id, frame.event_external_id
                    ),
                    "match_id": match_id,
                    "event_statsbomb_id": frame.event_external_id,
                    "visible_area": frame.visible_area,
                    "freeze_frame": frame.freeze_frame,
                }
            )

        # An open-ended stint ends at the match's last event, leaving out a
        # penalty shootout (period 5): its clock runs on from extra time, but
        # nobody is on the pitch for it. If the match has no events at all,
        # stints wait for the transform that has them.
        # (seconds, period) of that event.
        match_end = (
            self.matches.last_event(match_id)
            if data.events is None
            else max(
                (
                    (e.clock_seconds, int(e.columns["period"]))
                    for e in events
                    if e.columns["period"] != SHOOTOUT
                ),
                default=None,
            )
        )
        lineup_rows: list[dict[str, Any]] = []
        seen_players: set[str] = set()
        for lineup in data.lineups or []:
            player_key = lineup.player.external_id
            if player_key in seen_players:
                continue
            seen_players.add(player_key)
            lineup_id = stable_id(source, "lineup", data.external_id, player_key)
            lineup_rows.append(
                {
                    "id": lineup_id,
                    "match_id": match_id,
                    "team_id": teams[lineup.team.external_id],
                    "player_id": players[player_key],
                    "statsbomb_player_id": int(player_key),
                    "jersey_number": lineup.jersey_number,
                    "started": lineup.started,
                }
            )
            if match_end is None:
                continue
            for i, stint in enumerate(lineup.stints):
                from_seconds = stint.from_seconds
                if stint.position is None or from_seconds is None:
                    continue
                end_seconds, end_period = match_end
                to_seconds = (
                    end_seconds if stint.to_seconds is None else stint.to_seconds
                )
                to_period = (
                    max(end_period, stint.from_period)
                    if stint.to_period is None
                    else stint.to_period
                )
                rows.lineup_positions.append(
                    {
                        "id": stable_id(
                            source, "lineup_position", data.external_id, player_key, i
                        ),
                        "lineup_id": lineup_id,
                        "position_id": positions[stint.position.external_id],
                        "from_period": stint.from_period,
                        "to_period": to_period,
                        "from_seconds": from_seconds,
                        "to_seconds": max(to_seconds, from_seconds),
                        "start_reason": stint.start_reason,
                        "end_reason": stint.end_reason,
                    }
                )

        # Kinds that weren't fetched stay None, which keeps their clean rows.
        if data.events is not None:
            rows.events = event_rows
        if data.lineups is not None:
            rows.lineups = lineup_rows
        if data.frames is not None:
            rows.frames = frame_rows
        return rows
