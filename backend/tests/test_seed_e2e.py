"""The e2e seed (#154) gives the Playwright specs the data they pick from."""

import pytest
from sqlalchemy import text
from sqlmodel import Session

from app.core.config import settings
from tests.utils import seed_e2e


def _scalar(db: Session, sql: str) -> int:
    return db.execute(text(sql)).scalar_one()


def test_seed_loads_matches_players_and_xg_and_can_run_twice(db: Session) -> None:
    seed_e2e.seed()
    seed_e2e.seed()
    db.rollback()

    assert _scalar(db, "SELECT count(*) FROM soccer_match") == 2
    # Only the seed's own teams: never the real StatsBomb ids 147 and 200.
    teams = set(db.execute(text("SELECT external_id FROM team")).scalars())
    assert teams == {str(seed_e2e.HOME[0]), str(seed_e2e.AWAY[0])}
    assert teams.isdisjoint({"147", "200"})
    assert _scalar(db, "SELECT count(DISTINCT match_id) FROM event") == 1
    assert _scalar(db, "SELECT count(*) FROM lineup") == 10
    assert _scalar(db, "SELECT count(*) FROM player_match_stats WHERE xg > 0") >= 2
    # One player with minutes and one without, for the player spec.
    assert (
        _scalar(db, "SELECT count(*) FROM player_career_stats WHERE minutes_played > 0")
        >= 1
    )
    assert (
        _scalar(db, "SELECT count(*) FROM player_career_stats WHERE minutes_played = 0")
        >= 1
    )


def test_seed_refuses_outside_local_before_opening_a_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_session(*_: object) -> None:
        raise AssertionError("a session was opened")

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(seed_e2e, "Session", no_session)
    with pytest.raises(RuntimeError, match="not 'local'"):
        seed_e2e.seed()
