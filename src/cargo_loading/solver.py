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
from .packing import PackResult, pack_extreme_points, pack_first_fit
from .packing.soft import SOFT_STRATEGIES
from .solution import LoadedVehicle, Solution

Packer = Callable[[Vehicle, Sequence[Cargo]], PackResult]

METHODS = ("first_fit", "extreme_points")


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
) -> Solution:
    """Solve an instance with one of `METHODS` and return a timed `Solution`.

    first_fit uses a random (seeded) parcel order – the "no intelligence" baseline;
    extreme_points uses its LIFO-aware order. `soft_strategy` (one of `SOFT_STRATEGIES`)
    is passed to extreme_points; first_fit always treats soft parcels individually.

    `vehicle_id=None` runs the fleet selection loop starting from the assumed volume
    utilisation `fill0`; its iteration log is stored in `meta["fleet_log"]`. A given
    `vehicle_id` restricts the plan to that one type (Phase 2 behaviour).
    """
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; choose from {METHODS}")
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
