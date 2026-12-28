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
    MetricDef("xAG", decimal=True),
    MetricDef("SCA", decimal=False),
    MetricDef("GCA", decimal=False),
    MetricDef("Big chances created", decimal=False),
    MetricDef("Non-penalty goals", decimal=False),
    MetricDef("npxG", decimal=True),
    MetricDef("Big chances", decimal=False),
    MetricDef("Penalties", decimal=False),
    MetricDef("Penalties scored", of="Penalties", decimal=False),
    MetricDef("Open-play shots", decimal=False),
    MetricDef("Open-play xG", decimal=True),
    MetricDef("Set-piece shots", decimal=False),
    MetricDef("Set-piece xG", decimal=True),
    MetricDef("Short passes", decimal=False),
    MetricDef("Short passes completed", of="Short passes", decimal=False),
    MetricDef("Medium passes", decimal=False),
    MetricDef("Medium passes completed", of="Medium passes", decimal=False),
    MetricDef("Long passes", decimal=False),
    MetricDef("Long passes completed", of="Long passes", decimal=False),
    MetricDef("Passes under pressure", decimal=False),
    MetricDef(
        "Passes under pressure completed",
        of="Passes under pressure",
        decimal=False,
    ),
    MetricDef("Pressure regains", decimal=False),
    MetricDef("Counterpress regains", decimal=False),
    MetricDef("High turnovers", decimal=False),
    MetricDef("High turnovers to shot", decimal=False),
    MetricDef("GK launches", decimal=False),
    MetricDef("GK launches completed", of="GK launches", decimal=False),
    MetricDef("Team goals on pitch", decimal=False, player_only=True),
    MetricDef("Opp goals on pitch", decimal=False, player_only=True),
    MetricDef("Team xG on pitch", decimal=True, player_only=True),
    MetricDef("Opp xG on pitch", decimal=True, player_only=True),
)
