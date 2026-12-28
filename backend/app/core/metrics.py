"""Additive calculated metrics stored in `*_metric` tables beside event counts
and key stats.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class MetricDef:
    name: str
    metric_key: str | None = None
    of: str | None = None
    decimal: bool = True
    team_only: bool = False
    player_only: bool = False

    @property
    def key(self) -> str:
        return self.metric_key or self.name


METRICS: tuple[MetricDef, ...] = (
    MetricDef("Crosses completed", of="Crosses", decimal=False),
    MetricDef("Progressive passes", decimal=False),
    MetricDef("Progressive pass distance", decimal=True),
    MetricDef("Progressive passes received", decimal=False, player_only=True),
    MetricDef("Progressive carries", decimal=False),
    MetricDef("Progressive carry distance", decimal=True),
    MetricDef("Passes into final third", decimal=False),
    MetricDef("Carries into final third", decimal=False),
    MetricDef("Passes into penalty area", decimal=False),
    MetricDef("Carries into penalty area", decimal=False),
    MetricDef("Deep completions", decimal=False),
    MetricDef("Opponents bypassed", decimal=False),
    MetricDef(
        "Final third passes",
        of="_final_third_passes_total",
        decimal=False,
        team_only=True,
    ),
    MetricDef("Touches (Def 3rd)", decimal=False),
    MetricDef("Touches (Mid 3rd)", decimal=False),
    MetricDef("Touches (Att 3rd)", decimal=False),
    MetricDef("Touches (Att Pen)", decimal=False),
)
