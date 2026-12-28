"""The StatsBomb source adapter: raw payloads (statsbombpy's dict format, i.e.
the provider's JSON) → the canonical model.

Events and matches are flattened the way statsbombpy's DataFrames were
(`pass.end_location` → `pass_end_location`, `{"id", "name"}` → the name), so
the row models below parse them as they parsed DataFrame rows.
"""

import logging
import math
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from app.core.db import STATSBOMB_SOURCE_KEY
from app.core.models.raw_payload import RawKind
from app.transform.canonical import (
    CompetitionRef,
    CompetitionSeasonData,
    EntityRef,
    EventData,
    FormationData,
    FrameData,
    FreezeFramePlayer,
    LineupData,
    MatchData,
    PlayerRef,
    StintData,
    TeamRef,
)

logger = logging.getLogger(__name__)

PITCH_LENGTH = 120.0
PITCH_WIDTH = 80.0
MAX_CONTIGUOUS_INDEX_GAP = 2
OFF_BALL_EVENT_TYPES = frozenset(
    {"Pressure", "Dribbled Past", "Offside", "Shield", "Foul Committed"}
)
NON_TOUCH_GK_TYPES = frozenset({"Shot Faced", "Goal Conceded"})

END_LOCATION_FIELDS = ("pass_end_location", "shot_end_location", "carry_end_location")

# Metric/qualifier fields promoted to event columns (issue #33), by their
# flattened names.
METRIC_FIELDS = (
    "shot_statsbomb_xg",
    "pass_length",
    "pass_angle",
    "foul_committed_card",
    "bad_behaviour_card",
    "pass_height",
    "pass_body_part",
    "pass_outcome",
    "pass_type",
    "pass_technique",
    "shot_outcome",
    "shot_body_part",
    "shot_technique",
    "shot_type",
    "duel_type",
    "duel_outcome",
    "dribble_outcome",
    "ball_receipt_outcome",
    "interception_outcome",
    "goalkeeper_type",
    "goalkeeper_outcome",
    "goalkeeper_position",
    "goalkeeper_technique",
    "goalkeeper_body_part",
    "counterpress",
    "pass_cross",
    "pass_switch",
    "pass_through_ball",
    "pass_goal_assist",
    "pass_shot_assist",
    "pass_cut_back",
    "pass_deflected",
    "pass_no_touch",
    "pass_miscommunication",
    "shot_first_time",
    "shot_one_on_one",
    "shot_open_goal",
    "shot_deflected",
    "shot_redirect",
    "shot_saved_off_target",
    "shot_saved_to_post",
    "shot_follows_dribble",
    "dribble_nutmeg",
    "dribble_overrun",
    "dribble_no_touch",
    "foul_committed_advantage",
    "foul_committed_penalty",
    "foul_won_advantage",
    "foul_won_defensive",
    "foul_won_penalty",
    "pass_aerial_won",
    "clearance_aerial_won",
    "shot_aerial_won",
    "miscontrol_aerial_won",
    "ball_recovery_recovery_failure",
    "ball_recovery_offensive",
)

# Entities whose id statsbombpy keeps as `<key>_id` when it flattens an event.
_EVENT_ID_KEYS = {
    "possession_team",
    "player",
    "team",
    "pass_recipient",
    "substitution_outcome",
    "substitution_replacement",
}

# StatsBomb's position id for the goalkeeper; freeze frames carry no keeper flag.
GOALKEEPER_POSITION_ID = 1


class _StatsBombRow(BaseModel):
    # Keeps the fields a model doesn't declare: the event parser reads the
    # metric fields and entity ids from them.
    model_config = ConfigDict(extra="allow")


class StatsBombCompetitionRow(_StatsBombRow):
    competition_id: int
    season_id: int
    country_name: str | None = None
    competition_name: str = ""
    competition_gender: str | None = None
    competition_youth: bool | None = None
    competition_international: bool | None = None
    season_name: str = ""
    match_updated: str | None = None
    match_available: str | None = None
    match_updated_360: str | None = None
    match_available_360: str | None = None


class StatsBombMatchRow(_StatsBombRow):
    match_id: int
    match_date: str = ""
    kick_off: str | None = None
    home_team: str = ""
    away_team: str = ""
    home_score: int | None = None
    away_score: int | None = None
    stadium: str | None = None
    referee: str | None = None
    match_week: int | None = None
    competition_stage: str | None = None
    home_team_gender: str | None = None
    away_team_gender: str | None = None
    home_team_country_name: str | None = None
    away_team_country_name: str | None = None
    home_team_group: str | None = None
    away_team_group: str | None = None
    home_manager_name: str | None = None
    away_manager_name: str | None = None
    match_status: str | None = None
    last_updated: str | None = None
    match_status_360: str | None = None


class StatsBombEventRow(_StatsBombRow):
    id: str
    index: int
    period: int
    timestamp: str | None = None
    minute: int
    second: int
    type: str | None = None
    possession: int | None = None
    possession_team: str | None = None
    play_pattern: str | None = None
    team: str | None = None
    player: str | None = None
    location: list[float] | None = None
    duration: float | None = None
    under_pressure: bool | None = None
    off_camera: bool | None = None
    out: bool | None = None

    @field_validator(
        "type", "team", "player", "possession_team", "play_pattern", mode="before"
    )
    @classmethod
    def extract_name(cls, v: Any) -> Any:
        if isinstance(v, dict):
            return v.get("name")
        return v


class StatsBombLineupPlayerRow(_StatsBombRow):
    player_id: int
    player_name: str = ""
    player_nickname: str | None = None
    jersey_number: int = 0
    country: str | None = None
    positions: list[dict[str, Any]] = []

    @field_validator("country", mode="before")
    @classmethod
    def extract_country_name(cls, v: Any) -> Any:
        if isinstance(v, dict):
            return v.get("name")
        return v

    def is_starter(self) -> bool:
        return (
            bool(self.positions)
            and self.positions[0].get("start_reason") == "Starting XI"
        )


def _to_period(stint: dict[str, Any]) -> int | None:
    """The payload's `to_period`. StatsBomb leaves it out, with `to`, for a
    player still on at the final whistle: None then, so the transform takes
    the period of the match's last event. A stint with an end time but no
    period ends in the period it started."""
    if stint.get("to_period"):
        return int(stint["to_period"])
    if stint.get("to") is None:
        return None
    return int(stint.get("from_period") or 1)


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


def flatten_event(event: dict[str, Any]) -> dict[str, Any]:
    """statsbombpy's `flatten_event`, without mutating the payload: the event
    type's own attributes move to the top level under its prefix, and
    `{"id", "name"}` values become the name (plus `<key>_id` for entities)."""
    flat = dict(event)
    type_name = flat["type"]["name"]
    prefix = (
        "goalkeeper"
        if type_name == "Goal Keeper"
        else type_name.lower().replace(" ", "_").replace("*", "")
    )
    attributes = flat.pop(prefix, None)
    if isinstance(attributes, dict):
        for key, value in attributes.items():
            flat[f"{prefix}_{key}"] = value
    for key, value in list(flat.items()):
        if isinstance(value, dict) and "name" in value:
            flat[key] = value["name"]
            if key in _EVENT_ID_KEYS:
                flat[f"{key}_id"] = value["id"]
    return flat


def flatten_match(match: dict[str, Any]) -> dict[str, Any]:
    """A match as statsbombpy's `sb.matches()` DataFrame row named it."""
    flat = {k: v for k, v in match.items() if not isinstance(v, dict)}
    for side, manager in (("home_team", "home_manager"), ("away_team", "away_manager")):
        team = match.get(side) or {}
        flat[side] = team.get(f"{side}_name", "")
        for key in ("id", "gender", "group"):
            flat[f"{side}_{key}"] = team.get(f"{side}_{key}")
        flat[f"{side}_country_name"] = (team.get("country") or {}).get("name")
        flat[f"{manager}_name"] = (
            ", ".join(m["name"] for m in team.get("managers") or []) or None
        )
    for key in ("competition_stage", "stadium", "referee"):
        value = match.get(key) or {}
        flat[key] = value.get("name")
        flat[f"{key}_id"] = value.get("id")
    return flat


def _ref(value: Any) -> EntityRef | None:
    """A `{"id", "name"}` payload value as an entity reference."""
    if not isinstance(value, dict) or value.get("id") is None:
        return None
    return EntityRef(str(value["id"]), value.get("name") or str(value["id"]))


def _player(value: Any) -> PlayerRef | None:
    ref = _ref(value)
    return PlayerRef(ref.external_id, ref.name) if ref else None


def _team(external_id: Any, name: str | None) -> TeamRef | None:
    if external_id is None:
        return None
    return TeamRef(str(external_id), name or "")


def _is_off_ball_event(event: EventData) -> bool:
    type_name = event.columns.get("type_name")
    if type_name in OFF_BALL_EVENT_TYPES:
        return True
    return (
        type_name == "Goal Keeper"
        and event.columns.get("goalkeeper_type") in NON_TOUCH_GK_TYPES
    )


def _to_home_frame(point: tuple[float, float], is_home: bool) -> tuple[float, float]:
    return point if is_home else (PITCH_LENGTH - point[0], PITCH_WIDTH - point[1])


def _populate_ball_locations(
    events: list[EventData], home_team_external_id: str
) -> None:
    prev_event: EventData | None = None
    last_ball_home: tuple[float, float] | None = None

    for event in sorted(events, key=lambda e: int(e.columns["index"])):
        if (
            prev_event is None
            or event.columns.get("period") != prev_event.columns.get("period")
            or event.columns.get("possession") != prev_event.columns.get("possession")
            or int(event.columns["index"]) - int(prev_event.columns["index"])
            > MAX_CONTIGUOUS_INDEX_GAP
        ):
            last_ball_home = None

        is_home = event.team.external_id == home_team_external_id
        off_ball = _is_off_ball_event(event)

        if off_ball and last_ball_home is not None:
            bx, by = _to_home_frame(last_ball_home, is_home)
            event.columns["ball_location_x"] = bx
            event.columns["ball_location_y"] = by
        else:
            lx = event.columns.get("location_x")
            ly = event.columns.get("location_y")
            event.columns["ball_location_x"] = lx
            event.columns["ball_location_y"] = ly
            if not off_ball and lx is not None and ly is not None:
                ex = event.columns.get("end_location_x")
                ey = event.columns.get("end_location_y")
                end_x = ex if ex is not None and ey is not None else lx
                end_y = ey if ex is not None and ey is not None else ly
                last_ball_home = _to_home_frame((float(end_x), float(end_y)), is_home)

        prev_event = event


def _visible_area_centroid(visible_area: list[Any]) -> tuple[float, float] | None:
    points: list[tuple[float, float]] = []
    for i in range(0, len(visible_area) - 1, 2):
        x, y = visible_area[i], visible_area[i + 1]
        if isinstance(x, int | float) and isinstance(y, int | float):
            points.append((float(x), float(y)))
    if (
        len(points) >= 2
        and math.hypot(points[0][0] - points[-1][0], points[0][1] - points[-1][1])
        < 1e-3
    ):
        points.pop()
    if len(points) < 3:
        return None
    n = len(points)
    return (sum(p[0] for p in points) / n, sum(p[1] for p in points) / n)


def _flip_frame(frame: FrameData) -> FrameData:
    flipped_area = [
        PITCH_LENGTH - v
        if i % 2 == 0
        else PITCH_WIDTH - v
        if isinstance(v, int | float)
        else v
        for i, v in enumerate(frame.visible_area)
    ]
    flipped_players: list[Any] = []
    for entry in frame.freeze_frame:
        if isinstance(entry, dict):
            loc = entry.get("location")
            if (
                isinstance(loc, list)
                and len(loc) >= 2
                and isinstance(loc[0], int | float)
                and isinstance(loc[1], int | float)
            ):
                flipped_players.append(
                    {
                        **entry,
                        "location": [PITCH_LENGTH - loc[0], PITCH_WIDTH - loc[1]],
                    }
                )
                continue
        flipped_players.append(entry)
    return FrameData(
        event_external_id=frame.event_external_id,
        visible_area=flipped_area,
        freeze_frame=flipped_players,
    )


def _normalize_frames(
    events: list[EventData],
    frames: list[FrameData],
    home_team_external_id: str,
) -> list[FrameData]:
    frames_by_id = {frame.event_external_id: frame for frame in frames}
    normalized_by_id: dict[str, FrameData] = {}
    prev_frame_event: EventData | None = None
    prev_home_centroid: tuple[float, float] | None = None

    for event in sorted(events, key=lambda e: int(e.columns["index"])):
        frame = frames_by_id.get(event.external_id)
        if frame is None:
            continue

        if (
            prev_frame_event is None
            or event.columns.get("period") != prev_frame_event.columns.get("period")
            or int(event.columns["index"]) - int(prev_frame_event.columns["index"])
            > MAX_CONTIGUOUS_INDEX_GAP
        ):
            prev_home_centroid = None

        is_home = event.team.external_id == home_team_external_id
        should_flip: bool | None = None

        actor = next(
            (
                entry
                for entry in frame.freeze_frame
                if isinstance(entry, dict) and entry.get("actor")
            ),
            None,
        )
        ex = event.columns.get("location_x")
        ey = event.columns.get("location_y")
        actor_loc = actor.get("location") if actor is not None else None
        if (
            isinstance(actor_loc, list)
            and len(actor_loc) >= 2
            and isinstance(actor_loc[0], int | float)
            and isinstance(actor_loc[1], int | float)
            and ex is not None
            and ey is not None
        ):
            ax, ay = float(actor_loc[0]), float(actor_loc[1])
            fx, fy = float(ex), float(ey)
            dist_same = math.hypot(ax - fx, ay - fy)
            dist_flipped = math.hypot(ax - (PITCH_LENGTH - fx), ay - (PITCH_WIDTH - fy))
            if dist_flipped + 5.0 < dist_same:
                should_flip = True
            elif dist_same + 5.0 < dist_flipped:
                should_flip = False

        if should_flip is None:
            centroid = _visible_area_centroid(frame.visible_area)
            if centroid is not None and prev_home_centroid is not None:
                same_home = _to_home_frame(centroid, is_home)
                flipped_home = _to_home_frame(centroid, not is_home)
                dist_same_c = math.hypot(
                    same_home[0] - prev_home_centroid[0],
                    same_home[1] - prev_home_centroid[1],
                )
                dist_flipped_c = math.hypot(
                    flipped_home[0] - prev_home_centroid[0],
                    flipped_home[1] - prev_home_centroid[1],
                )
                should_flip = dist_flipped_c + 5.0 < dist_same_c
            else:
                should_flip = False

        normalized = _flip_frame(frame) if should_flip else frame
        normalized_by_id[frame.event_external_id] = normalized
        norm_centroid = _visible_area_centroid(normalized.visible_area)
        prev_home_centroid = (
            _to_home_frame(norm_centroid, is_home)
            if norm_centroid is not None
            else None
        )
        prev_frame_event = event

    return [normalized_by_id.get(frame.event_external_id, frame) for frame in frames]


class StatsBombAdapter:
    """Implements `app.transform.canonical.SourceAdapter` for StatsBomb."""

    source_key = STATSBOMB_SOURCE_KEY

    def competition_season(self, payload: Any) -> CompetitionSeasonData:
        """A `competitions` raw row: one competition season."""
        row = StatsBombCompetitionRow.model_validate(payload)
        return CompetitionSeasonData(
            external_id=f"{row.competition_id}:{row.season_id}",
            competition=CompetitionRef(
                str(row.competition_id),
                row.competition_name,
                country_name=row.country_name,
                gender=row.competition_gender,
                is_youth=row.competition_youth,
                is_international=row.competition_international,
            ),
            season=EntityRef(str(row.season_id), row.season_name),
            columns={
                "match_updated": row.match_updated,
                "match_available": row.match_available,
                "match_updated_360": row.match_updated_360,
                "match_available_360": row.match_available_360,
            },
        )

    def match(self, payloads: Mapping[RawKind, Any]) -> MatchData:
        """One match's latest raw rows, by kind; `matches` is required."""
        payload = payloads[RawKind.MATCHES]
        row = StatsBombMatchRow.model_validate(flatten_match(payload))
        flat = row.model_dump()
        competition = payload["competition"]
        season = payload["season"]

        def manager(side: str) -> EntityRef | None:
            managers = (payload.get(side) or {}).get("managers") or []
            # The FK points at one manager; the name column lists them all.
            return _ref(managers[0]) if managers else None

        home = TeamRef(
            str(flat["home_team_id"]),
            row.home_team,
            gender=row.home_team_gender,
            country_name=row.home_team_country_name,
        )
        away = TeamRef(
            str(flat["away_team_id"]),
            row.away_team,
            gender=row.away_team_gender,
            country_name=row.away_team_country_name,
        )
        events = payloads.get(RawKind.EVENTS)
        lineups = payloads.get(RawKind.LINEUPS)
        frames = payloads.get(RawKind.FRAMES)
        parsed_events = (
            None
            if events is None
            else [e for e in (self._event(v) for v in events.values()) if e is not None]
        )
        parsed_frames = None if frames is None else self._frames(frames)
        if parsed_events is not None:
            _populate_ball_locations(parsed_events, home.external_id)
        if parsed_events is not None and parsed_frames is not None:
            parsed_frames = _normalize_frames(
                parsed_events, parsed_frames, home.external_id
            )
        return MatchData(
            external_id=str(row.match_id),
            competition_season=CompetitionSeasonData(
                external_id=f"{competition['competition_id']}:{season['season_id']}",
                competition=CompetitionRef(
                    str(competition["competition_id"]),
                    competition.get("competition_name") or "",
                    country_name=competition.get("country_name"),
                    gender=row.home_team_gender,
                ),
                season=EntityRef(
                    str(season["season_id"]), season.get("season_name") or ""
                ),
            ),
            home_team=home,
            away_team=away,
            referee=_ref(payload.get("referee")),
            stadium=_ref(payload.get("stadium")),
            home_manager=manager("home_team"),
            away_manager=manager("away_team"),
            competition_stage=_ref(payload.get("competition_stage")),
            columns={
                "statsbomb_id": row.match_id,
                "match_date": row.match_date[:20],
                "kick_off": row.kick_off[:20] if row.kick_off else None,
                "home_score": row.home_score,
                "away_score": row.away_score,
                "stadium": row.stadium,
                "referee": row.referee,
                "match_week": row.match_week,
                "competition_stage_name": row.competition_stage,
                "home_team_gender": row.home_team_gender,
                "away_team_gender": row.away_team_gender,
                "home_team_country_name": row.home_team_country_name,
                "away_team_country_name": row.away_team_country_name,
                "home_team_group": row.home_team_group,
                "away_team_group": row.away_team_group,
                "home_manager_name": row.home_manager_name,
                "away_manager_name": row.away_manager_name,
                "match_status": row.match_status,
                "last_updated": row.last_updated,
                "match_status_360": row.match_status_360,
            },
            events=parsed_events,
            lineups=None if lineups is None else self._lineups(lineups),
            frames=parsed_frames,
        )

    def _event(self, payload: dict[str, Any]) -> EventData | None:
        flat = flatten_event(payload)
        row = StatsBombEventRow.model_validate(flat)
        team = _team(flat.get("team_id"), row.team)
        if team is None:
            # team_id is NOT NULL on event.
            logger.warning("Skipping event %s: it has no team", row.id)
            return None
        location = row.location
        end_location = next((flat[f] for f in END_LOCATION_FIELDS if flat.get(f)), None)
        tactics = flat.get("tactics")
        formation = None
        if (
            row.type in ("Starting XI", "Tactical Shift")
            and isinstance(tactics, dict)
            and tactics.get("formation") is not None
        ):
            formation = FormationData(
                formation=str(int(tactics["formation"])),
                slots=[
                    (
                        _player(slot.get("player")),
                        _ref(slot.get("position")),
                        slot.get("jersey_number"),
                    )
                    for slot in tactics.get("lineup") or []
                ],
            )
        return EventData(
            external_id=row.id,
            team=team,
            possession_team=_team(flat.get("possession_team_id"), row.possession_team),
            player=(
                PlayerRef(str(flat["player_id"]), row.player or str(flat["player_id"]))
                if flat.get("player_id") is not None
                else None
            ),
            pass_recipient=(
                PlayerRef(
                    str(flat["pass_recipient_id"]),
                    flat.get("pass_recipient") or str(flat["pass_recipient_id"]),
                )
                if flat.get("pass_recipient_id") is not None
                else None
            ),
            columns={
                "index": row.index,
                "period": row.period,
                "timestamp": row.timestamp,
                "minute": row.minute,
                "second": row.second,
                "type_name": row.type or "",
                "possession": row.possession,
                "play_pattern_name": row.play_pattern,
                "location_x": location[0] if location else None,
                "location_y": location[1] if location else None,
                "end_location_x": end_location[0] if end_location else None,
                "end_location_y": end_location[1] if end_location else None,
                "end_location_z": (
                    end_location[2] if end_location and len(end_location) >= 3 else None
                ),
                "duration": row.duration,
                "under_pressure": row.under_pressure,
                "off_camera": row.off_camera,
                "out": row.out,
                **{field: flat.get(field) for field in METRIC_FIELDS},
            },
            related_events=list(flat.get("related_events") or []),
            key_pass_event=flat.get("shot_key_pass_id"),
            assisted_shot_event=flat.get("pass_assisted_shot_id"),
            formation=formation,
            freeze_frame=[
                FreezeFramePlayer(
                    player=_player(entry.get("player")),
                    position=_ref(entry.get("position")),
                    location_x=(entry.get("location") or [None, None])[0],
                    location_y=(entry.get("location") or [None, None])[1],
                    is_teammate=bool(entry.get("teammate")),
                    is_keeper=(entry.get("position") or {}).get("id")
                    == GOALKEEPER_POSITION_ID,
                )
                for entry in flat.get("shot_freeze_frame") or []
            ],
        )

    def _lineups(self, payload: dict[str, Any]) -> list[LineupData]:
        lineups = []
        for team_lineup in payload.values():
            team = TeamRef(str(team_lineup["team_id"]), team_lineup["team_name"])
            for entry in team_lineup.get("lineup") or []:
                row = StatsBombLineupPlayerRow.model_validate(entry)
                lineups.append(
                    LineupData(
                        team=team,
                        player=PlayerRef(
                            str(row.player_id),
                            row.player_name,
                            nickname=row.player_nickname,
                            nationality=row.country,
                        ),
                        jersey_number=row.jersey_number,
                        started=row.is_starter(),
                        stints=[
                            StintData(
                                position=_ref(
                                    {
                                        "id": stint.get("position_id"),
                                        "name": stint.get("position"),
                                    }
                                ),
                                from_seconds=parse_clock(stint.get("from")),
                                to_seconds=parse_clock(stint.get("to")),
                                from_period=int(stint.get("from_period") or 1),
                                to_period=_to_period(stint),
                                start_reason=str(stint.get("start_reason") or "")[:100],
                                end_reason=str(stint.get("end_reason") or "")[:100],
                            )
                            for stint in row.positions
                        ],
                    )
                )
        return lineups

    def _frames(self, payload: list[dict[str, Any]]) -> list[FrameData]:
        return [
            FrameData(
                event_external_id=frame["event_uuid"],
                visible_area=frame.get("visible_area") or [],
                freeze_frame=frame.get("freeze_frame") or [],
            )
            for frame in payload
            if frame.get("event_uuid")
        ]
