"""The `sort` / `order` values each paged list endpoint accepts. Typing the
query params with these makes FastAPI answer 422 to anything else; the
repositories map each name to a column (`repositories/ordering.py`)."""

from typing import Literal

SortOrder = Literal["asc", "desc"]

EventSort = Literal[
    "index",
    "period",
    "time",
    "possession",
    "play_pattern_name",
    "type_name",
    "duration",
]
MatchSort = Literal[
    "match_week", "match_date", "competition_stage_name", "fixture", "stadium"
]
PlayerSort = Literal["name", "nationality", "statsbomb_id", "match_count"]
