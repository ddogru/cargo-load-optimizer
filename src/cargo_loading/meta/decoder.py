"""Chromosome decoder shared by the metaheuristics.

Both BRKGA and simulated annealing search over the same representation: a vector of
random keys in [0, 1), two per parcel.

* **order key** `k_i`: parcels are loaded in order of `(-stop_i, k_i)`. The stop part keeps
  the LIFO structure (later stops first, at the cab); the key decides the order *within*
  a stop – which is exactly what the greedy heuristic gets wrong when it packs badly.
* **orientation key** `o_i`: `< 1/3` → let the Extreme Points merit choose the orientation,
  `< 2/3` → prefer unrotated, otherwise prefer rotated (falls back to the other
  orientation if the preferred one fits nowhere).

The decoder runs the Extreme Points packer with that order on a **fixed list of
vehicles** (largest first, each gets what the previous ones left) and returns the
monetised objective Z. Vehicles that stay empty are not used and cost nothing, so a
better order that frees a vehicle is rewarded automatically; parcels left over cost γ
each, so incomplete plans are allowed during the search but never win against a
complete one.

Why random keys? Any key vector decodes to a valid plan (the packer enforces all hard
constraints), so crossover and mutation never create infeasible offspring – no repair
step is needed (Bean 1994; Gonçalves & Resende 2013 for 3D packing).
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from ..kpi import compute_kpis
from ..models import Cargo, Instance, Vehicle
from ..objective import ObjectiveConfig, evaluate
from ..packing import pack_extreme_points
from ..solution import LoadedVehicle, Solution


def heuristic_keys(cargos: Sequence[Cargo]) -> np.ndarray:
    """The chromosome that reproduces the plain Extreme Points heuristic.

    Order keys follow `lifo_order` within each stop; orientation keys are 0 ("free").
    Seeding the search with it guarantees the metaheuristic never ends worse than the
    heuristic on the same fleet (elitism keeps it).
    """
    from ..packing import lifo_order

    n = len(cargos)
    rank = {c.id: r for r, c in enumerate(lifo_order(cargos))}
    keys = np.zeros(2 * n)
    keys[:n] = [rank[c.id] / n for c in cargos]  # monotone in the heuristic order
    return keys


@dataclass
class Decoded:
    z: float
    solution: Solution


@dataclass
class Decoder:
    instance: Instance
    vehicles: list[Vehicle]  # the fixed fleet, packed largest first
    config: ObjectiveConfig = field(default_factory=ObjectiveConfig)
    support_ratio: float = 0.8
    soft_strategy: str = "individual"
    evaluations: int = 0

    def __post_init__(self) -> None:
        self.cargos = list(self.instance.cargos)
        self.n = len(self.cargos)
        self.vehicles = sorted(self.vehicles, key=lambda v: (-v.volume, v.cost, v.id))

    @property
    def size(self) -> int:
        return 2 * self.n

    def decode(self, keys: np.ndarray) -> Decoded:
        self.evaluations += 1
        t0 = time.perf_counter()
        order_keys, orient_keys = keys[: self.n], keys[self.n :]
        idx = sorted(range(self.n), key=lambda i: (-self.cargos[i].stop, order_keys[i]))
        remaining = [self.cargos[i] for i in idx]
        pref: dict[str, bool] = {}
        for i, c in enumerate(self.cargos):
            if orient_keys[i] >= 2 / 3:
                pref[c.id] = True
            elif orient_keys[i] >= 1 / 3:
                pref[c.id] = False

        loads: list[LoadedVehicle] = []
        per_type: dict[str, int] = {}
        for v in self.vehicles:
            if not remaining:
                break
            res = pack_extreme_points(
                v,
                remaining,
                support_ratio=self.support_ratio,
                order=None,
                soft_strategy=self.soft_strategy,
                orient_pref=pref,
            )
            if res.placements:
                per_type[v.id] = per_type.get(v.id, 0) + 1
                loads.append(LoadedVehicle(f"{v.id}#{per_type[v.id]}", v.id, res.placements))
            remaining = list(res.unplaced)

        sol = Solution(
            instance_name=self.instance.name,
            loads=loads,
            unassigned=[c.id for c in remaining],
            runtime_s=time.perf_counter() - t0,
        )
        z = evaluate(self.instance, compute_kpis(self.instance, sol), self.config).total
        return Decoded(z, sol)
