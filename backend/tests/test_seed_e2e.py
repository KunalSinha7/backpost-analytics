"""The e2e seed (#154) gives the Playwright specs the data they pick from."""

from sqlalchemy import text
from sqlmodel import Session

from tests.utils.seed_e2e import seed


def _scalar(db: Session, sql: str) -> int:
    return db.execute(text(sql)).scalar_one()


def test_seed_loads_matches_players_and_xg_and_can_run_twice(db: Session) -> None:
    seed()
    seed()
    db.rollback()

    assert _scalar(db, "SELECT count(*) FROM soccer_match") == 2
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
