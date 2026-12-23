from typing import Any

from sqlalchemy import Integer, func
from sqlalchemy import cast as cast_sql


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
