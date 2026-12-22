from sqlmodel import Session

from app.transform.row_counts import TABLES, diff_report, row_counts
from tests.utils.statsbomb_raw import (
    HOME,
    event_payload,
    events_payload,
    lineup_player,
    lineups_payload,
    match_payload,
    store_and_transform,
)


def test_row_counts_and_diff_report(db: Session) -> None:
    before = row_counts(db)
    assert set(TABLES) < set(before)
    store_and_transform(
        db,
        97080,
        matches=match_payload(97080),
        events=events_payload(event_payload(1), event_payload(2)),
        lineups=lineups_payload((HOME, [lineup_player(98080, "Counted")])),
    )
    after = row_counts(db)
    changes = {name: after[name] - before[name] for name in after}
    assert (changes["soccer_match"], changes["event"], changes["lineup"]) == (1, 2, 1)
    # Transformed rows all have uuid5 ids.
    for table in ("event", "lineup", "frame360"):
        assert changes[f"{table} rows without a uuid5 id"] == 0

    lines = {
        line[:30].strip(): line.split()
        for line in diff_report(before, after).splitlines()
    }
    assert lines["event"][-3:] == [str(before["event"]), str(after["event"]), "+2"]
    assert lines["referee"][-1] == "+0"
