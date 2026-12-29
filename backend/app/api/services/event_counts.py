from collections.abc import Iterable

from app.core.event_fields import CountRow


def by_type(rows: Iterable[CountRow]) -> list[tuple[CountRow, list[CountRow]]]:
    """Each type's total row with its qualifier rows. Types keep the order
    they come in; a type's breakdown is ordered by qualifier, then by count,
    most first."""
    totals: list[CountRow] = []
    breakdowns: dict[str, list[CountRow]] = {}
    for row in rows:
        if row[1] == "":
            totals.append(row)
        else:
            breakdowns.setdefault(row[0], []).append(row)
    return [
        (
            total,
            sorted(breakdowns.get(total[0], []), key=lambda r: (r[1], -r[3], r[2])),
        )
        for total in totals
    ]
