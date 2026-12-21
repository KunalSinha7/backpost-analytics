"""StatsBomb raw payloads in the provider's JSON shape (statsbombpy's dict
format), and a helper that stores them and runs the match transform."""

import uuid
from typing import Any

from sqlmodel import Session, select

from app.core.db import STATSBOMB_SOURCE_KEY
from app.core.models.data_source import DataSource
from app.core.models.raw_payload import RawKind
from app.ingestion.repositories.raw_payload import RawPayloadRepository
from app.transform.services.match import TransformService
from app.transform.statsbomb import StatsBombAdapter

Team = tuple[int, str]

HOME: Team = (147, "Team A")
AWAY: Team = (200, "Team B")


def match_payload(
    match_id: int,
    *,
    competition_id: int = 9900,
    season_id: int = 9900,
    home: Team = HOME,
    away: Team = AWAY,
    **fields: Any,
) -> dict[str, Any]:
    return {
        "match_id": match_id,
        "match_date": "2099-06-01",
        "kick_off": "15:00:00.000",
        "competition": {
            "competition_id": competition_id,
            "country_name": "Test Country",
            "competition_name": "Test League",
        },
        "season": {"season_id": season_id, "season_name": "2099"},
        "home_team": {
            "home_team_id": home[0],
            "home_team_name": home[1],
            "home_team_gender": "male",
            "country": {"id": 1, "name": "Testland"},
        },
        "away_team": {
            "away_team_id": away[0],
            "away_team_name": away[1],
            "away_team_gender": "male",
            "country": {"id": 1, "name": "Testland"},
        },
        "home_score": 2,
        "away_score": 1,
        "match_week": 1,
        "competition_stage": {"id": 1, "name": "Regular Season"},
        "match_status": "available",
        "last_updated": "2099-06-02T00:00:00",
        "match_status_360": "unscheduled",
        **fields,
    }


def event_payload(
    index: int,
    *,
    type_name: str = "Pass",
    team: Team = HOME,
    player: tuple[int, str] | None = None,
    minute: int = 0,
    second: int = 0,
    event_id: str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "id": event_id or str(uuid.uuid4()),
        "index": index,
        "period": 1,
        "timestamp": f"00:{minute:02d}:{second:02d}.000",
        "minute": minute,
        "second": second,
        "type": {"id": 1, "name": type_name},
        "possession": 1,
        "possession_team": {"id": team[0], "name": team[1]},
        "play_pattern": {"id": 1, "name": "Regular Play"},
        "team": {"id": team[0], "name": team[1]},
        "location": [60.0, 40.0],
        "duration": 0.5,
        **fields,
    }
    if player is not None:
        event["player"] = {"id": player[0], "name": player[1]}
    return event


def events_payload(*events: dict[str, Any]) -> dict[str, Any]:
    """Keyed by event id, as `sb.events(fmt="dict")` returns them."""
    return {event["id"]: event for event in events}


def stint(
    position: tuple[int, str] = (23, "Center Forward"),
    start: str = "00:00",
    end: str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    return {
        "position_id": position[0],
        "position": position[1],
        "from": start,
        "to": end,
        "from_period": 1,
        "to_period": None if end is None else 2,
        "start_reason": "Starting XI",
        "end_reason": "Final Whistle",
        **fields,
    }


def lineup_player(
    player_id: int,
    name: str,
    *,
    positions: list[dict[str, Any]] | None = None,
    nickname: str | None = None,
    country: str = "France",
    jersey_number: int = 10,
) -> dict[str, Any]:
    return {
        "player_id": player_id,
        "player_name": name,
        "player_nickname": nickname,
        "jersey_number": jersey_number,
        "country": {"id": 1, "name": country},
        "cards": [],
        "positions": [stint()] if positions is None else positions,
    }


def lineups_payload(*teams: tuple[Team, list[dict[str, Any]]]) -> dict[str, Any]:
    """Keyed by team id, as `sb.lineups(fmt="dict")` returns them."""
    return {
        str(team_id): {"team_id": team_id, "team_name": name, "lineup": players}
        for (team_id, name), players in teams
    }


def store_raw(db: Session, external_id: str, **payloads: Any) -> None:
    """Write raw rows by kind name (`matches=…, events=…`) and commit."""
    source = db.exec(
        select(DataSource).where(DataSource.key == STATSBOMB_SOURCE_KEY)
    ).one()
    raw = RawPayloadRepository(db, source.id)
    for kind, payload in payloads.items():
        raw.upsert(RawKind(kind), external_id, payload)
    db.commit()


def transform_match(db: Session, match_id: int) -> uuid.UUID:
    """Run the match transform in `db` and commit, as the task does."""
    result = TransformService(db, StatsBombAdapter()).transform_match(str(match_id))
    db.commit()
    assert result is not None
    return result


def store_and_transform(db: Session, match_id: int, **payloads: Any) -> uuid.UUID:
    store_raw(db, str(match_id), **payloads)
    return transform_match(db, match_id)
