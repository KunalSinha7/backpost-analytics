"""Seed the database for the Playwright specs in CI, where nothing can be
ingested over the network (#154).

Two matches go through the real pipeline: raw rows, transform, stats and
rollups. One has lineups, events and xG; the other has no events. The home
team has a player who never plays, so the "no minutes" spec has someone too.

    python -m tests.utils.seed_e2e

Safe to run twice: raw rows are upserted and clean ids are stable.
"""

from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.core.queue import procrastinate_app
from tests.utils.stats import run_stats_jobs
from tests.utils.statsbomb_raw import (
    event_payload,
    events_payload,
    lineup_player,
    lineups_payload,
    match_payload,
    stint,
    store_and_transform,
)

# Provider ids in one block above any StatsBomb id (they stay below 2^31, the
# int column limit), so seeding the dev database can't attach fixtures to real
# teams, players, stadiums, referees, matches or competitions.
HOME = (2_099_000_001, "Seed Home FC")
AWAY = (2_099_000_002, "Seed Away FC")

STRIKER = (2_099_000_011, "Ada Striker")
WINGER = (2_099_000_012, "Bea Winger")
BENCH = (2_099_000_013, "Cal Bench")
KEEPER = (2_099_000_014, "Dee Keeper")
DEFENDER = (2_099_000_015, "Eli Defender")

WITH_EVENTS = 2_099_000_021
WITHOUT_EVENTS = 2_099_000_022

COMPETITION = 2_099_000_041
SEASON = 2_099_000_042

CATALOG = {
    "competition_id": COMPETITION,
    "season_id": SEASON,
    "stadium": {"id": 2_099_000_031, "name": "Test Stadium"},
    "referee": {"id": 2_099_000_032, "name": "Test Referee"},
}


def _lineups() -> dict:
    return lineups_payload(
        (
            HOME,
            [
                lineup_player(*STRIKER, jersey_number=9),
                lineup_player(
                    *WINGER,
                    positions=[
                        stint(
                            (17, "Right Wing"),
                            start="60:00",
                            start_reason="Substitution - On",
                        )
                    ],
                ),
                lineup_player(*BENCH, positions=[], jersey_number=12),
            ],
        ),
        (
            AWAY,
            [
                lineup_player(*KEEPER, positions=[stint((1, "Goalkeeper"))]),
                lineup_player(*DEFENDER, positions=[stint((4, "Center Back"))]),
            ],
        ),
    )


def _events() -> dict:
    def shot(i: int, player: tuple[int, str], xg: float, **fields):
        return event_payload(
            i,
            type_name="Shot",
            player=player,
            minute=10 * i,
            event_id=f"00000000-0000-4000-8000-{i:012d}",
            shot={"statsbomb_xg": xg, "outcome": {"id": 97, "name": "Goal"}},
            **{"team": HOME, **fields},
        )

    events = [
        *(
            event_payload(
                i,
                team=HOME,
                player=STRIKER,
                minute=i,
                event_id=f"00000000-0000-4000-8000-{i:012d}",
            )
            for i in range(1, 4)
        ),
        shot(4, STRIKER, 0.35),
        shot(5, WINGER, 0.12, period=2),
        event_payload(
            6,
            type_name="Bad Behaviour",
            team=HOME,
            player=BENCH,
            minute=50,
            event_id="00000000-0000-4000-8000-000000000006",
        ),
        shot(7, DEFENDER, 0.05, team=AWAY, period=2),
        event_payload(
            8,
            type_name="Half End",
            team=HOME,
            period=2,
            minute=92,
            second=30,
            event_id="00000000-0000-4000-8000-000000000008",
        ),
    ]
    return events_payload(*events)


def seed() -> None:
    if settings.ENVIRONMENT != "local":
        raise RuntimeError(
            f"Refusing to seed: this writes fake 2099 matches, but ENVIRONMENT is "
            f"{settings.ENVIRONMENT!r}, not 'local'."
        )
    with procrastinate_app.open(), Session(engine) as db:
        store_and_transform(
            db,
            WITH_EVENTS,
            matches=match_payload(WITH_EVENTS, home=HOME, away=AWAY, **CATALOG),
            events=_events(),
            lineups=_lineups(),
        )
        store_and_transform(
            db,
            WITHOUT_EVENTS,
            matches=match_payload(
                WITHOUT_EVENTS,
                home=HOME,
                away=AWAY,
                match_date="2099-05-01",
                **CATALOG,
            ),
            lineups=_lineups(),
        )
        run_stats_jobs(db)


if __name__ == "__main__":
    try:
        seed()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
