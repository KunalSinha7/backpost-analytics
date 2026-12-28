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
)
