"""High-level entry point: instance in, complete `Solution` out.

Two ways to choose the vehicles:

- `vehicle_id=None` (default, Phase 3): minimum-cost fleet selection with a repack/upgrade
  feedback loop over all vehicle types (`cargo_loading.fleet`).
- `vehicle_id="V1"`: the Phase 2 behaviour – vehicles of that ONE type are filled one
  after another. Kept for backward compatibility and as the comparison baseline.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Sequence

from .fleet import fits_empty, select_fleet_and_pack
from .models import Cargo, Instance, Vehicle
from .objective import ObjectiveConfig
from .packing import PackResult, pack_extreme_points, pack_first_fit
from .packing.soft import SOFT_STRATEGIES
from .solution import LoadedVehicle, Solution

Packer = Callable[[Vehicle, Sequence[Cargo]], PackResult]

METHODS = ("first_fit", "extreme_points", "brkga", "sa")
METAHEURISTICS = ("brkga", "sa")


def pack_into_vehicles(
    instance: Instance,
    vehicle: Vehicle,
    cargos: Sequence[Cargo],
    packer: Packer,
) -> tuple[list[LoadedVehicle], list[str]]:
    """Fill vehicles of one type one after another until everything is loaded."""
    remaining = [c for c in cargos if fits_empty(c, vehicle)]
    unassigned = [c.id for c in cargos if not fits_empty(c, vehicle)]
    loads: list[LoadedVehicle] = []
    while remaining:
        if vehicle.available is not None and len(loads) >= vehicle.available:
            break
        res = packer(vehicle, remaining)
        if not res.placements:  # nothing fits any more (should not happen after _fits_empty)
            break
        loads.append(LoadedVehicle(f"{vehicle.id}#{len(loads) + 1}", vehicle.id, res.placements))
        remaining = res.unplaced
    unassigned += [c.id for c in remaining]
    return loads, unassigned


def solve(
    instance: Instance,
    method: str = "extreme_points",
    *,
    vehicle_id: str | None = None,
    support_ratio: float = 0.8,
    seed: int = 0,
    soft_strategy: str = "individual",
    fill0: float = 1.0,
    max_evals: int = 300,
    time_limit: float | None = None,
    objective: ObjectiveConfig | None = None,
) -> Solution:
    """Solve an instance with one of `METHODS` and return a timed `Solution`.

    first_fit uses a random (seeded) parcel order – the "no intelligence" baseline;
    extreme_points uses its LIFO-aware order. `soft_strategy` (one of `SOFT_STRATEGIES`)
    is passed to extreme_points; first_fit always treats soft parcels individually.

    brkga / sa start from the extreme_points plan and improve it with at most `max_evals`
    decoder calls (optionally also stopped by `time_limit` seconds), see `meta.search`.
    `objective` (brkga / sa only) is the objective the search minimises; default: the
    monetised one.

    `vehicle_id=None` runs the fleet selection loop starting from the assumed volume
    utilisation `fill0`; its iteration log is stored in `meta["fleet_log"]`. A given
    `vehicle_id` restricts the plan to that one type (Phase 2 behaviour).
    """
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; choose from {METHODS}")
    if method in METAHEURISTICS:
        return _solve_meta(
            instance,
            method,
            vehicle_id=vehicle_id,
            support_ratio=support_ratio,
            seed=seed,
            soft_strategy=soft_strategy,
            fill0=fill0,
            max_evals=max_evals,
            time_limit=time_limit,
            objective=objective,
        )
    if soft_strategy not in SOFT_STRATEGIES:
        raise ValueError(f"unknown soft_strategy {soft_strategy!r}; choose from {SOFT_STRATEGIES}")

    t0 = time.perf_counter()
    cargos = list(instance.cargos)
    if method == "first_fit":
        random.Random(seed).shuffle(cargos)

        def packer(v: Vehicle, cs: Sequence[Cargo]) -> PackResult:
            return pack_first_fit(v, cs, support_ratio=support_ratio)
    else:

        def packer(v: Vehicle, cs: Sequence[Cargo]) -> PackResult:
            return pack_extreme_points(
                v, cs, support_ratio=support_ratio, soft_strategy=soft_strategy
            )

    meta: dict = {
        "seed": seed,
        "support_ratio": support_ratio,
        "soft_strategy": soft_strategy if method == "extreme_points" else "individual",
        "fill0": fill0,
    }
    if vehicle_id is not None:
        vehicle = instance.vehicle_by_id()[vehicle_id]
        loads, unassigned = pack_into_vehicles(instance, vehicle, cargos, packer)
        meta["vehicle_type"] = vehicle.id
    else:
        res = select_fleet_and_pack(instance, packer, cargos=cargos, fill0=fill0)
        loads, unassigned = res.loads, res.unassigned
        meta["fleet"] = res.fleet
        meta["fleet_log"] = res.log
    return Solution(
        instance_name=instance.name,
        loads=loads,
        unassigned=unassigned,
        algorithm=method,
        runtime_s=time.perf_counter() - t0,
        meta=meta,
    )


def _solve_meta(
    instance: Instance,
    method: str,
    *,
    vehicle_id: str | None,
    support_ratio: float,
    seed: int,
    soft_strategy: str,
    fill0: float,
    max_evals: int,
    time_limit: float | None,
    objective: ObjectiveConfig | None = None,
) -> Solution:
    """Greedy start (extreme_points + fleet loop), then metaheuristic improvement."""
    from .meta.decoder import Decoded, Decoder
    from .meta.search import improve

    def search(dec: Decoder, sd: int, budget: int, limit: float | None):
        if method == "brkga":
            from .meta.brkga import BRKGAParams, brkga

            r = brkga(dec, seed=sd, params=BRKGAParams(max_evals=budget, time_limit=limit))
        else:
            from .meta.sa import SAParams, simulated_annealing

            r = simulated_annealing(
                dec, seed=sd, params=SAParams(max_evals=budget, time_limit=limit)
            )
        best: Decoded = r.best
        return best, r.history

    t0 = time.perf_counter()
    start = solve(
        instance,
        "extreme_points",
        vehicle_id=vehicle_id,
        support_ratio=support_ratio,
        seed=seed,
        soft_strategy=soft_strategy,
        fill0=fill0,
    )
    improved = improve(
        instance,
        start,
        search,
        max_evals=max_evals,
        time_limit=time_limit,
        seed=seed,
        downsize_tries=0 if vehicle_id is not None else 2,
        support_ratio=support_ratio,
        soft_strategy=soft_strategy,
        config=objective,
    )
    improved.algorithm = method
    improved.runtime_s = time.perf_counter() - t0
    improved.meta = {**start.meta, **improved.meta, "max_evals": max_evals}
    return improved
