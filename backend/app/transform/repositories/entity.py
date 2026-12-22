"""Get-or-create for the shared entities (team, player, competition, ...).

A match transform never deletes these. Each is inserted with
`INSERT … ON CONFLICT DO NOTHING` and then selected, so two transforms creating
the same new player don't collide: the second waits for the first to commit
and then finds its row. Rows are written in external id order, and tables in
the order the transform calls them, so concurrent transforms take row locks in
the same order and can't deadlock each other. The inserts name no conflict
target: both transforms build the same uuid5 id, so the primary key can be the
constraint that conflicts, not just (source_id, external_id).

Attributes (name, nickname, ...) come from the most recently fetched payload:
a payload overwrites them only when its `fetched_at` is newer than the row's
`attrs_fetched_at`, and only with values it has. References without a
`fetched_at` (e.g. a player named in an event) create a missing row but never
overwrite one. An older payload may fill a gap, and there the result depends on
processing order: with one timestamp per row, not per field, the first older
payload to fill a gap wins. Per-field timestamps belong to #134.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import fields
from datetime import datetime
from typing import Any

from sqlalchemy import Table, and_, bindparam, case, cast, func, or_, update
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, SQLModel, col, select

from app.core.models.competition import Competition, CompetitionSeason, Season
from app.core.models.player import Player
from app.core.models.team import TeamAlias
from app.transform.canonical import CompetitionSeasonData, EntityRef
from app.transform.ids import stable_id
from app.transform.repositories import sql_table

# (reference, fetched_at of the payload it came from, or None)
SourcedRef = tuple[EntityRef, datetime | None]

_SOURCE_KEY = ["source_id", "external_id"]

# competition's NOT NULL columns, for a new row whose payload lacks them.
_COMPETITION_DEFAULTS: dict[str, Any] = {
    "country_name": "",
    "gender": "male",
    "is_youth": False,
    "is_international": False,
}


def _newer(fetched_at: datetime | None, than: datetime | None) -> bool:
    return fetched_at is not None and (than is None or fetched_at > than)


class EntityRepository:
    def __init__(self, session: Session, source_id: uuid.UUID, source_key: str) -> None:
        self.session = session
        self.source_id = source_id
        self.source_key = source_key

    def resolve(
        self, model: type[SQLModel], refs: Iterable[SourcedRef]
    ) -> dict[str, uuid.UUID]:
        """Get-or-create these entities; returns their ids by external id.
        Of several references to one entity, the most recently fetched wins."""
        best: dict[str, SourcedRef] = {}
        for ref, fetched_at in refs:
            current = best.get(ref.external_id)
            if current is None or _newer(fetched_at, current[1]):
                best[ref.external_id] = (ref, fetched_at)
        if not best:
            return {}

        table = sql_table(model)
        rows = []
        for external_id in sorted(best):
            ref, fetched_at = best[external_id]
            row: dict[str, Any] = {f.name: getattr(ref, f.name) for f in fields(ref)}
            row |= {
                "id": stable_id(self.source_key, table.name, external_id),
                "source_id": self.source_id,
                "attrs_fetched_at": fetched_at,
            }
            if model is Player:
                # NOT NULL and unique until #134 relaxes it.
                row["statsbomb_id"] = int(external_id)
            rows.append(row)
        self._get_or_create(
            table,
            rows,
            _SOURCE_KEY,
            defaults=_COMPETITION_DEFAULTS if model is Competition else {},
        )
        return dict(
            self.session.execute(
                select(table.c.external_id, table.c.id).where(
                    table.c.source_id == self.source_id,
                    table.c.external_id.in_(list(best)),
                )
            )
            .tuples()
            .all()
        )

    def add_team_aliases(self, aliases: Iterable[tuple[str, uuid.UUID, str]]) -> None:
        """Record every (team external id, team id, name) spelling seen."""
        rows = [
            {
                "id": stable_id(self.source_key, "team_alias", external_id, name),
                "team_id": team_id,
                "source_id": self.source_id,
                "name": name,
            }
            for external_id, team_id, name in sorted(set(aliases))
            if name
        ]
        if rows:
            self.session.execute(
                insert(sql_table(TeamAlias)).values(rows).on_conflict_do_nothing()
            )

    def competition_season(
        self,
        data: CompetitionSeasonData,
        fetched_at: datetime | None,
        *,
        create: bool = True,
    ) -> uuid.UUID | None:
        """Get-or-create a competition season with its competition and season.
        With `create=False`, only update one that exists (None if not)."""
        table = sql_table(CompetitionSeason)
        if not create and self._competition_season_id(data) is None:
            return None
        competition_id = self.resolve(Competition, [(data.competition, fetched_at)])
        season_id = self.resolve(Season, [(data.season, fetched_at)])
        row = {
            "id": stable_id(self.source_key, table.name, data.external_id),
            "competition_id": competition_id[data.competition.external_id],
            "season_id": season_id[data.season.external_id],
            **data.columns,
            "attrs_fetched_at": fetched_at,
        }
        self._get_or_create(table, [row], ["competition_id", "season_id"])
        return self._competition_season_id(data)

    def _competition_season_id(self, data: CompetitionSeasonData) -> uuid.UUID | None:
        return self.session.exec(
            select(CompetitionSeason.id)
            .join(
                Competition,
                col(Competition.id) == col(CompetitionSeason.competition_id),
            )
            .join(Season, col(Season.id) == col(CompetitionSeason.season_id))
            .where(
                Competition.source_id == self.source_id,
                Competition.external_id == data.competition.external_id,
                Season.source_id == self.source_id,
                Season.external_id == data.season.external_id,
            )
        ).first()

    def _get_or_create(
        self,
        table: Table,
        rows: list[dict[str, Any]],
        key: list[str],
        defaults: Mapping[str, Any] = {},
    ) -> None:
        """Insert missing rows, with `defaults` for what the payload lacks, then
        update the attributes of existing ones: the most recently fetched
        payload wins. `rows` share their keys."""
        new_rows = [
            {c: defaults.get(c) if v is None else v for c, v in row.items()}
            for row in rows
        ]
        self.session.execute(insert(table).values(new_rows).on_conflict_do_nothing())
        updates = [row for row in rows if row["attrs_fetched_at"] is not None]
        if not updates:
            return
        attrs = [c for c in updates[0] if c not in {*key, "id", "statsbomb_id"}]
        # Cast, because Postgres can't tell the type of a NULL parameter.
        new = {c: cast(bindparam(f"new_{c}"), table.c[c].type) for c in attrs}
        newer = or_(
            table.c.attrs_fetched_at.is_(None),
            table.c.attrs_fetched_at < new["attrs_fetched_at"],
        )
        # A value the payload lacks is not a correction (StatsBomb leaves a
        # player's nickname out of some lineups): it never erases a known one,
        # and an older payload may still fill a gap.
        fills_gap = [and_(table.c[c].is_(None), new[c].is_not(None)) for c in attrs]
        stmt = (
            update(table)
            .where(
                *(table.c[k] == bindparam(f"key_{k}") for k in key),
                or_(newer, *fills_gap),
            )
            .values(
                {
                    c: case(
                        (newer, func.coalesce(new[c], table.c[c])),
                        else_=func.coalesce(table.c[c], new[c]),
                    )
                    for c in attrs
                }
            )
        )
        self.session.execute(
            stmt,
            [
                {f"key_{k}": row[k] for k in key}
                # An empty name is a missing one too.
                | {f"new_{c}": None if row[c] == "" else row[c] for c in attrs}
                for row in updates
            ],
        )
