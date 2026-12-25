"""Shapes the stats tables' rows for the API (#166): each event type with its
qualifier breakdown, and the stored key stats with their percentages.

A count row is (type_name, qualifier, value, count); see core.key_stats.
"""

from collections.abc import Iterable, Mapping

from app.core.key_stats import KEY_STATS, CountRow

# (name, total, pct): a key stat, or a value such as xG placed like one.
Stat = tuple[str, float, float | None]


def key_stats(stored: Mapping[str, int], *, team: bool = False) -> list[Stat]:
    """(name, total, pct) for every key stat, in KEY_STATS order, from the
    stored totals; team-only ones only for a team. A stat without a stored
    row is 0. pct is None for a stat without `of`, or when that stat is 0."""
    stats = [s for s in KEY_STATS if team or not s.team_only]
    result: list[Stat] = []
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

Layout = dict[str, list[tuple[str, int, int]]]


def with_values(stats: list[Stat], values: Mapping[str, float]) -> list[Stat]:
    """Add stats kept on the stats rows rather than counted from events, such
    as xG, so the stat_group tables place them like key stats. Values stay
    unrounded so rates match the stats rows' own (xg_per_90)."""
    return [(name, v, None) for name, v in values.items()] + stats


# Stats added by with_values: decimals, such as xG, rather than counts.
DECIMAL = frozenset({"xG", "xGA"})


def in_sections(
    stats: list[Stat], layout: Layout
) -> list[tuple[str, str, float, float | None]]:
    """(name, section, total, pct): key stats ordered by section, then by
    position in it, from the stat_group tables. A stat in several sections
    comes once per section. Unplaced stats go in OTHER, last, in catalog
    order."""
    last = [(OTHER, 1 << 30, 0)]
    # Sections sharing a position are kept apart, in name order.
    placed = [
        (where, i, name, total, pct)
        for i, (name, total, pct) in enumerate(stats)
        for where in layout.get(name, last)
    ]
    placed.sort(key=lambda p: (p[0][1], p[0][0], p[0][2], p[1]))
    return [(name, where[0], total, pct) for where, _, name, total, pct in placed]
