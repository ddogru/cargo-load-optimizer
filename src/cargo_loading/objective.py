"""Objective function: turns KPIs into a single number to minimise.

Two designs (docs/PROBLEM_DEFINITION.md §7):

* **monetized** – every term in TL: trip cost + α·rehandling + β·D + γ·unassigned.
  α, β, γ are derived from interpretable parameters (minutes per rehandling, ...), so a
  reviewer can check the trade-offs ("is one rehandling worth 20 TL?").
* **simple** – a weighted sum of raw values with unit weights; the naive baseline that the
  experiments compare against.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Literal

from .kpi import KPIReport
from .models import Instance

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "configs" / "default.toml"


@dataclass
class ObjectiveConfig:
    mode: Literal["monetized", "simple"] = "monetized"
    minutes_per_rehandling: float = 2.0
    labour_cost_per_minute: float = 10.0
    cog_penalty_ratio: float = 0.10
    unassigned_penalty_ratio: float = 1.1  # > 1: leaving a parcel never ties with a trip
    # weights of the "simple" design
    w_cost: float = 1.0
    w_rehandling: float = 1.0
    w_cog: float = 1.0
    w_unassigned: float = 1.0

    def __post_init__(self) -> None:
        if self.mode not in ("monetized", "simple"):
            raise ValueError(f"unknown objective mode {self.mode!r}")

    @property
    def alpha(self) -> float:
        """TL per rehandling."""
        return self.minutes_per_rehandling * self.labour_cost_per_minute

    def beta(self, instance: Instance) -> float:
        """TL for a CoG deviation of D = 1, scaled to the cheapest vehicle's trip cost."""
        costs = [v.cost for v in instance.vehicles]
        return self.cog_penalty_ratio * min(costs) if costs else 0.0

    def gamma(self, instance: Instance) -> float:
        """TL per unassigned parcel, scaled to the most expensive vehicle's trip cost."""
        costs = [v.cost for v in instance.vehicles]
        return self.unassigned_penalty_ratio * max(costs) if costs else 0.0


def load_config(path: str | Path | None = None) -> ObjectiveConfig:
    """Read `[objective]` (and `[objective.simple]`) from a TOML file.

    Without a path the repository's configs/default.toml is used; if the package is
    installed without the repository (no such file), the built-in defaults apply. They are
    the same values.
    """
    if path is None and not DEFAULT_CONFIG_PATH.exists():
        return ObjectiveConfig()
    data = tomllib.loads(Path(path or DEFAULT_CONFIG_PATH).read_text(encoding="utf-8"))
    section = dict(data.get("objective", {}))
    simple = section.pop("simple", {})
    known = {f.name for f in fields(ObjectiveConfig)}
    values = {**section, **simple}
    unknown = set(values) - known
    if unknown:
        raise ValueError(f"unknown objective keys: {sorted(unknown)}")
    return ObjectiveConfig(**values)


@dataclass
class ObjectiveBreakdown:
    """Each term already multiplied by its weight; `total` is their sum."""

    cost: float
    rehandling: float
    cog: float
    unassigned: float
    total: float


def evaluate(
    instance: Instance, kpis: KPIReport, config: ObjectiveConfig | None = None
) -> ObjectiveBreakdown:
    cfg = config or ObjectiveConfig()
    if cfg.mode == "monetized":
        terms = (
            kpis.total_cost,
            cfg.alpha * kpis.rehandling,
            cfg.beta(instance) * kpis.cog_deviation,
            cfg.gamma(instance) * kpis.n_unassigned,
        )
    else:
        terms = (
            cfg.w_cost * kpis.total_cost,
            cfg.w_rehandling * kpis.rehandling,
            cfg.w_cog * kpis.cog_deviation,
            cfg.w_unassigned * kpis.n_unassigned,
        )
    return ObjectiveBreakdown(*terms, total=sum(terms))
