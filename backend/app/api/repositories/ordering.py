from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import Integer, func
from sqlalchemy import cast as cast_sql

from app.api.sorting import SortOrder


def newest_season_first(name: Any) -> list[Any]:
    """Season names have no date column: "2015/2016", or "2016" for a
    single-year tournament. Order by start year, then end year, newest first,
    so "2016" comes before "2015/2016" and after "2016/2017". Names without a
    year go last. Shared by the player and team stats endpoints."""

    def year(pattern: str) -> Any:
        return cast_sql(func.substring(name, pattern), Integer)

    return [
        year(r"^\d{4}").desc().nulls_last(),
        year(r"\d{4}$").desc().nulls_last(),
        name,
    ]


def sort_clauses(
    columns: Mapping[str, Any],
    sort: str | None,
    order: SortOrder | None,
    default: Sequence[Any],
    tiebreaker: Any,
) -> list[Any]:
    """ORDER BY for a list endpoint's `sort` / `order` params.

    `columns` is the allowlist: it maps each sortable name to its SQL
    expression. The routes type `sort` as a Literal of those names, so an
    unknown one is a 422 before it gets here. Without `sort` the endpoint's
    `default` order stays. The unique `tiebreaker` goes last, so pages never
    overlap or skip rows. NULLs sort last in either direction."""
    if sort is None:
        return [*default, tiebreaker]
    direction = (lambda e: e.desc()) if order == "desc" else (lambda e: e.asc())
    return [direction(columns[sort]).nulls_last(), tiebreaker]
