"""Row counts of the clean tables, for the P3 cutover's diff report (#130).

    python -m app.transform.row_counts > before.json      # before the cutover
    python -m app.transform.row_counts --diff before.json # after the queue drains

`--diff -` reads the saved counts from stdin.

Counts can legitimately change where StatsBomb corrected data, so the report is
reviewed, not asserted.
"""

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session

from app.core.db import engine

TABLES = [
    "competition",
    "season",
    "competition_season",
    "competition_stage",
    "team",
    "team_alias",
    "player",
    "position",
    "referee",
    "stadium",
    "manager",
    "soccer_match",
    "event",
    "event_relation",
    "match_formation",
    "match_formation_slot",
    "shot_freeze_frame",
    "frame360",
    "lineup",
    "lineup_position",
]

# Not tables, but worth watching across the cutover.
EXTRA_COUNTS = {
    # 0 once every match has been re-transformed from raw rows: until then,
    # equal row counts only mean that nothing has happened yet.
    **{
        f"{table} rows without a uuid5 id": f"SELECT count(*) FROM {table}"
        " WHERE substr(id::text, 15, 1) <> '5'"
        for table in ("event", "lineup", "frame360")
    },
    "matches with events": "SELECT count(DISTINCT match_id) FROM event",
    "event assist links": "SELECT count(*) FROM event WHERE key_pass_event_id IS NOT NULL"
    " OR assisted_shot_event_id IS NOT NULL",
    "frame360 linked to an event": "SELECT count(*) FROM frame360 WHERE event_id IS NOT NULL",
}


def row_counts(session: Session) -> dict[str, int]:
    queries = {t: f"SELECT count(*) FROM {t}" for t in TABLES} | EXTRA_COUNTS
    return {
        name: session.connection().execute(text(sql)).scalar_one()
        for name, sql in queries.items()
    }


def diff_report(before: dict[str, int], after: dict[str, int]) -> str:
    width = max(map(len, after))
    lines = [f"{'table':<{width}}  {'before':>9}  {'after':>9}  {'change':>9}"]
    for name, count in after.items():
        old = before.get(name, 0)
        lines.append(f"{name:<{width}}  {old:>9}  {count:>9}  {count - old:>+9}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Row counts of the clean tables (P3 cutover report)."
    )
    parser.add_argument(
        "--diff", metavar="BEFORE_JSON", help="compare with saved counts"
    )
    args = parser.parse_args()
    with Session(engine) as session:
        counts = row_counts(session)
    if args.diff:
        saved = sys.stdin.read() if args.diff == "-" else Path(args.diff).read_text()
        sys.stdout.write(diff_report(json.loads(saved), counts) + "\n")
    else:
        sys.stdout.write(json.dumps(counts, indent=2) + "\n")


if __name__ == "__main__":
    main()
