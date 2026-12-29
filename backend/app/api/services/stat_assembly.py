from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.api.services.stat_formulas import FORMULA_RESOLVERS
from app.core.models.stat_definition import StatDefinition, StatKind, StatScope

GOALKEEPING = "Goalkeeping"
OTHER = "Other"

Layout = dict[str, list[tuple[str, int, int]]]


@dataclass(frozen=True)
class AssembledStat:
    key: str
    name: str
    group: str
    total: float
    pct: float | None
    rated: bool
    decimal: bool
    ratio: bool
    keeper_only: bool


def _resolve_value(
    defn: StatDefinition,
    stored_values: Mapping[str, float],
    column_values: Mapping[str, float],
) -> float:
    if defn.kind in (StatKind.EVENT_COUNT, StatKind.CALCULATED):
        return stored_values.get(defn.key, 0.0)
    if defn.kind in (StatKind.COLUMN, StatKind.FORMULA):
        return FORMULA_RESOLVERS[defn.key](stored_values, column_values)
    raise ValueError(f"Unsupported visible stat kind: {defn.kind}")


def assemble_stats(
    definitions: Sequence[StatDefinition],
    layout: Layout,
    stored_values: Mapping[str, float],
    column_values: Mapping[str, float],
    *,
    team: bool,
    keeper: bool,
) -> list[AssembledStat]:
    entries: list[tuple[bool, bool, int, str, int, int, str, AssembledStat]] = []
    for defn in definitions:
        if not defn.is_active or defn.is_hidden:
            continue
        if team and defn.scope == StatScope.PLAYER:
            continue
        if not team and defn.scope == StatScope.TEAM:
            continue

        total = _resolve_value(defn, stored_values, column_values)
        if defn.rated_of_key is not None:
            base = (
                stored_values[defn.rated_of_key]
                if defn.rated_of_key in stored_values
                else column_values.get(defn.rated_of_key, 0.0)
            )
            pct = round(100.0 * total / base, 1) if base else None
        else:
            pct = None

        places = layout.get(defn.key) or [(OTHER, 1 << 30, defn.sort_order)]
        for group_name, group_pos, member_pos in places:
            if (
                not team
                and not keeper
                and (group_name == GOALKEEPING or defn.keeper_only)
            ):
                continue
            stat = AssembledStat(
                key=defn.key,
                name=defn.display_name,
                group=group_name,
                total=total,
                pct=pct,
                rated=defn.rated_of_key is not None,
                decimal=defn.decimal,
                ratio=defn.ratio,
                keeper_only=defn.keeper_only,
            )
            entries.append(
                (
                    group_name == OTHER,
                    team and group_name == GOALKEEPING,
                    group_pos,
                    group_name,
                    member_pos,
                    defn.sort_order,
                    defn.key,
                    stat,
                )
            )

    entries.sort(key=lambda item: item[:7])
    return [item[7] for item in entries]
