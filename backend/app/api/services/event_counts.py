"""Shapes the stats tables' rows for the API (#166): each event type with its
qualifier breakdown, and the stored key stats with their percentages.

A count row is (type_name, qualifier, value, count); see core.key_stats.
"""

from collections.abc import Iterable, Mapping

from app.core.key_stats import KEY_STATS, CountRow

__all__ = ["CountRow"]


def key_stats(
    stored: Mapping[str, int], *, team: bool = False
) -> list[tuple[str, int, float | None]]:
    """(name, total, pct) for every key stat, in KEY_STATS order, from the
    stored totals; team-only ones only for a team. A stat without a stored
    row is 0. pct is None for a stat without `of`, or when that stat is 0."""
    stats = [s for s in KEY_STATS if team or not s.team_only]
    result = []
    for s in stats:
        total = stored.get(s.name, 0)
        base = stored.get(s.of, 0) if s.of else 0
        pct = round(100.0 * total / base, 1) if base else None
        result.append((s.name, total, pct))
    return result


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


# The section of a key stat without a stat_group_member row: shown last.
OTHER = "Other"

# Key stats with a percentage (a share of another stat). Their pct is null
# when that stat is 0, so pages decide on columns from this, not the values.
RATED = frozenset(s.name for s in KEY_STATS if s.of)

Layout = dict[str, tuple[str, int, int]]


def in_sections(
    stats: list[tuple[str, int, float | None]], layout: Layout
) -> list[tuple[str, str, int, float | None]]:
    """(name, section, total, pct): key stats ordered by section, then by
    position in it, from the stat_group tables. Unplaced stats go in OTHER,
    last, in catalog order."""
    last = (OTHER, 1 << 30, 0)
    # Sections sharing a position are kept apart, in name order.
    placed = [
        (layout.get(name, last), i, name, total, pct)
        for i, (name, total, pct) in enumerate(stats)
    ]
    placed.sort(key=lambda p: (p[0][1], p[0][0], p[0][2], p[1]))
    return [(name, where[0], total, pct) for where, _, name, total, pct in placed]
