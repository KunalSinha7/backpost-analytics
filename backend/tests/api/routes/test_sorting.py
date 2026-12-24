"""`sort` / `order` on the list endpoints the paged tables read (#153)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.config import settings
from tests.utils.soccer import (
    create_competition,
    create_event,
    create_lineup,
    create_match,
)

BASE = f"{settings.API_V1_STR}/soccer"
PAGE = 2


def _all_pages(
    client: TestClient, headers: dict, path: str, params: dict[str, Any]
) -> list[dict]:
    """Every row of the endpoint, fetched `PAGE` rows at a time."""
    rows: list[dict] = []
    while True:
        response = client.get(
            f"{BASE}{path}",
            params={**params, "skip": len(rows), "limit": PAGE},
            headers=headers,
        )
        assert response.status_code == 200
        data = response.json()["data"]
        rows += data
        if len(data) < PAGE:
            return rows


@pytest.fixture
def matches(db: Session) -> dict[str, Any]:
    comp = create_competition(db, statsbomb_id=9300, season_id=9300)
    for i, (home, stadium) in enumerate(
        [
            ("Delta", "Z"),
            ("Alpha", "Y"),
            ("Echo", "X"),
            ("Bravo", "W"),
            ("Charlie", "V"),
        ]
    ):
        m = create_match(
            db,
            comp.id,
            statsbomb_id=93000 + i,
            home_team=home,
            match_date=f"2099-01-0{i + 1}",
        )
        m.stadium = stadium
        db.add(m)
    db.commit()
    return {"competition_season_id": str(comp.id)}


def test_matches_sort_across_pages(
    client: TestClient, superuser_token_headers: dict, matches: dict[str, Any]
) -> None:
    def teams(**params: str) -> list[str]:
        rows = _all_pages(
            client, superuser_token_headers, "/matches/", {**matches, **params}
        )
        return [r["home_team"] for r in rows]

    assert teams(sort="fixture", order="asc") == [
        "Alpha", "Bravo", "Charlie", "Delta", "Echo",
    ]  # fmt: skip
    assert teams(sort="fixture", order="desc") == [
        "Echo", "Delta", "Charlie", "Bravo", "Alpha",
    ]  # fmt: skip
    assert teams(sort="stadium", order="asc") == [
        "Charlie", "Bravo", "Echo", "Alpha", "Delta",
    ]  # fmt: skip
    assert teams(sort="match_date") == ["Delta", "Alpha", "Echo", "Bravo", "Charlie"]
    # No sort: newest match first, as before.
    assert teams() == ["Charlie", "Bravo", "Echo", "Alpha", "Delta"]


@pytest.fixture
def players(db: Session) -> None:
    comp = create_competition(db, statsbomb_id=9310, season_id=9310)
    # Matches played: Cara 3, Abel 1, Dana 2.
    for name, sb_id, country, played in [
        ("Cara Sort", 931003, "Chile", 3),
        ("Abel Sort", 931001, "Brazil", 1),
        ("Dana Sort", 931004, "Spain", 2),
    ]:
        for n in range(played):
            match = create_match(db, comp.id, statsbomb_id=sb_id * 10 + n)
            create_lineup(
                db,
                match.id,
                player_name=name,
                statsbomb_player_id=sb_id,
                country_name=country,
            )


@pytest.mark.usefixtures("players")
def test_players_sort_across_pages(
    client: TestClient, superuser_token_headers: dict
) -> None:
    def names(**params: str) -> list[str]:
        rows = _all_pages(
            client,
            superuser_token_headers,
            "/players/",
            {"name_search": "Sort", **params},
        )
        return [r["name"] for r in rows]

    abel, cara, dana = "Abel Sort", "Cara Sort", "Dana Sort"
    assert names(sort="name", order="desc") == [dana, cara, abel]
    assert names(sort="match_count", order="desc") == [cara, dana, abel]
    assert names(sort="match_count", order="asc") == [abel, dana, cara]
    assert names(sort="nationality", order="asc") == [abel, cara, dana]
    assert names(sort="statsbomb_id", order="desc") == [dana, cara, abel]
    # No sort: by name, as before.
    assert names() == [abel, cara, dana]


@pytest.fixture
def competitions(db: Session) -> None:
    for i, (name, country) in enumerate(
        [("Gamma Cup", "Peru"), ("Alpha Cup", "Chad"), ("Beta Cup", "Oman")]
    ):
        create_competition(
            db,
            statsbomb_id=9320 + i,
            season_id=9320 + i,
            competition_name=name,
            country_name=country,
            season_name=f"20{30 - i}",
        )


@pytest.mark.usefixtures("competitions")
def test_competitions_sort_across_pages(
    client: TestClient, superuser_token_headers: dict
) -> None:
    def names(**params: str) -> list[str]:
        rows = _all_pages(client, superuser_token_headers, "/competitions/", params)
        return [
            r["competition_name"]
            for r in rows
            if r["competition_name"].endswith(" Cup")
        ]

    assert names(sort="competition_name", order="desc") == [
        "Gamma Cup", "Beta Cup", "Alpha Cup",
    ]  # fmt: skip
    assert names(sort="country_name") == ["Alpha Cup", "Beta Cup", "Gamma Cup"]
    assert names(sort="season_name") == ["Beta Cup", "Alpha Cup", "Gamma Cup"]
    # No sort: by competition name, as before.
    assert names() == ["Alpha Cup", "Beta Cup", "Gamma Cup"]


@pytest.fixture
def events(db: Session) -> str:
    comp = create_competition(db, statsbomb_id=9330, season_id=9330)
    match = create_match(db, comp.id, statsbomb_id=93300)
    for index, type_name, minute, possession in [
        (1, "Pass", 5, 3),
        (2, "Shot", 1, 1),
        (3, "Carry", 9, 5),
        (4, "Duel", 2, 2),
        (5, "Block", 7, 4),
    ]:
        create_event(
            db,
            match.id,
            index=index,
            type_name=type_name,
            minute=minute,
            possession=possession,
        )
    return str(match.id)


def test_events_sort_across_pages(
    client: TestClient, superuser_token_headers: dict, events: str
) -> None:
    def types(**params: str) -> list[str]:
        rows = _all_pages(
            client,
            superuser_token_headers,
            "/events/",
            {"match_id": events, **params},
        )
        return [r["type_name"] for r in rows]

    assert types(sort="type_name") == ["Block", "Carry", "Duel", "Pass", "Shot"]
    assert types(sort="type_name", order="desc") == [
        "Shot", "Pass", "Duel", "Carry", "Block",
    ]  # fmt: skip
    assert types(sort="time") == ["Shot", "Duel", "Pass", "Block", "Carry"]
    assert types(sort="possession", order="desc") == [
        "Carry", "Block", "Pass", "Duel", "Shot",
    ]  # fmt: skip
    assert types(sort="index", order="desc") == [
        "Block", "Duel", "Carry", "Shot", "Pass",
    ]  # fmt: skip
    # No sort: by index, as before.
    assert types() == ["Pass", "Shot", "Carry", "Duel", "Block"]


def test_events_ties_page_deterministically(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(db, statsbomb_id=9331, season_id=9331)
    match = create_match(db, comp.id, statsbomb_id=93310)
    for index in range(1, 6):
        create_event(db, match.id, index=index, type_name="Pass")
    rows = _all_pages(
        client,
        superuser_token_headers,
        "/events/",
        {"match_id": str(match.id), "sort": "type_name"},
    )
    assert len({r["id"] for r in rows}) == 5


@pytest.mark.parametrize(
    ("path", "extra"),
    [
        ("/matches/", {}),
        ("/players/", {}),
        ("/competitions/", {}),
        ("/events/", {"match_id": "00000000-0000-0000-0000-000000000000"}),
    ],
)
@pytest.mark.parametrize("bad", [{"sort": "nope"}, {"order": "sideways"}])
def test_invalid_sort_or_order_is_422(
    client: TestClient,
    superuser_token_headers: dict,
    path: str,
    extra: dict[str, str],
    bad: dict[str, str],
) -> None:
    response = client.get(
        f"{BASE}{path}", params={**extra, **bad}, headers=superuser_token_headers
    )
    assert response.status_code == 422
