"""The canonical model a source adapter produces from raw payloads (#130).

Shared entities (teams, players, ...) are referenced by the source's own id,
never by our uuids: the transform resolves them to rows. Column values are
named after the clean tables they end up in.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.models.raw_payload import RawKind


@dataclass(frozen=True)
class EntityRef:
    """A shared entity as the source identifies it."""

    external_id: str
    name: str


@dataclass(frozen=True)
class TeamRef(EntityRef):
    gender: str | None = None
    country_name: str | None = None


@dataclass(frozen=True)
class PlayerRef(EntityRef):
    nickname: str | None = None
    nationality: str | None = None


@dataclass(frozen=True)
class CompetitionRef(EntityRef):
    # None when the payload doesn't say, so it can't overwrite a known value.
    country_name: str | None = None
    gender: str | None = None
    is_youth: bool | None = None
    is_international: bool | None = None


@dataclass
class CompetitionSeasonData:
    external_id: str
    competition: CompetitionRef
    season: EntityRef
    # competition_season columns (match_updated, match_available, ...)
    columns: dict[str, Any] = field(default_factory=dict)


@dataclass
class FormationData:
    formation: str
    # (player, position, jersey number), in the source's order
    slots: list[tuple[PlayerRef | None, EntityRef | None, int | None]]


@dataclass
class FreezeFramePlayer:
    player: PlayerRef | None
    position: EntityRef | None
    location_x: float | None
    location_y: float | None
    is_teammate: bool
    is_keeper: bool


@dataclass
class EventData:
    external_id: str
    team: TeamRef
    possession_team: TeamRef | None
    player: PlayerRef | None
    pass_recipient: PlayerRef | None
    # event columns other than ids and foreign keys
    columns: dict[str, Any]
    related_events: list[str] = field(default_factory=list)
    key_pass_event: str | None = None
    assisted_shot_event: str | None = None
    formation: FormationData | None = None
    freeze_frame: list[FreezeFramePlayer] = field(default_factory=list)

    @property
    def clock_seconds(self) -> int:
        return int(self.columns["minute"]) * 60 + int(self.columns["second"])


@dataclass
class StintData:
    """One stint in a position, in seconds of match time. A None `to_seconds`
    means the player was still on at the final whistle, and a None
    `to_period` that the payload didn't say: both resolve to the match's last
    event."""

    position: EntityRef | None
    from_seconds: int | None
    to_seconds: int | None
    from_period: int
    to_period: int | None
    start_reason: str
    end_reason: str


@dataclass
class LineupData:
    team: TeamRef
    player: PlayerRef
    jersey_number: int
    started: bool
    stints: list[StintData]


@dataclass
class FrameData:
    event_external_id: str
    visible_area: list[Any]
    freeze_frame: list[Any]


@dataclass
class MatchData:
    external_id: str
    # From the match payload alone; the transform prefers the competitions
    # payload when there is one.
    competition_season: CompetitionSeasonData
    home_team: TeamRef
    away_team: TeamRef
    referee: EntityRef | None
    stadium: EntityRef | None
    home_manager: EntityRef | None
    away_manager: EntityRef | None
    competition_stage: EntityRef | None
    # soccer_match columns other than ids and foreign keys
    columns: dict[str, Any]
    # None when that payload hasn't been fetched: its clean rows are kept. An
    # empty list clears them.
    events: list[EventData] | None = None
    lineups: list[LineupData] | None = None
    frames: list[FrameData] | None = None


class SourceAdapter(Protocol):
    """Turns one source's raw payloads into the canonical model. The
    transform resolves entities under `source_key`'s data_source row."""

    source_key: str

    def competition_season(self, payload: Any) -> CompetitionSeasonData:
        """A `competitions` raw row."""
        ...

    def match(self, payloads: Mapping[RawKind, Any]) -> MatchData:
        """One match's latest raw rows, by kind; `matches` is required."""
        ...
