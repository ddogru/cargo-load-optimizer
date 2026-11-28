"""High-level entry point: instance in, complete `Solution` out.

Phase 2 version: all parcels go into vehicles of ONE type (by default the largest),
opening a new vehicle whenever the current one is full. Proper minimum-cost fleet
selection with a feedback loop replaces this in Phase 3; the function signature stays.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Sequence

from .models import Cargo, Instance, Vehicle
from .packing import PackResult, pack_extreme_points, pack_first_fit
from .solution import LoadedVehicle, Solution

Packer = Callable[[Vehicle, Sequence[Cargo]], PackResult]

METHODS = ("first_fit", "extreme_points")


def _fits_empty(cargo: Cargo, vehicle: Vehicle) -> bool:
    """Can the parcel fit alone in an empty vehicle (in some allowed orientation)?"""
    if cargo.height > vehicle.height or cargo.weight > vehicle.max_payload:
        return False
    dims = [(cargo.length, cargo.width)]
    if cargo.can_rotate:
        dims.append((cargo.width, cargo.length))
    return any(l_ <= vehicle.length and w_ <= vehicle.width for l_, w_ in dims)


def pack_into_vehicles(
    instance: Instance,
    vehicle: Vehicle,
    cargos: Sequence[Cargo],
    packer: Packer,
) -> tuple[list[LoadedVehicle], list[str]]:
    """Fill vehicles of one type one after another until everything is loaded."""
    remaining = [c for c in cargos if _fits_empty(c, vehicle)]
    unassigned = [c.id for c in cargos if not _fits_empty(c, vehicle)]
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
) -> Solution:
    """Solve an instance with one of `METHODS` and return a timed `Solution`.

    first_fit uses a random (seeded) parcel order – the "no intelligence" baseline;
    extreme_points uses its LIFO-aware order.
    """
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; choose from {METHODS}")
    vehicles = instance.vehicle_by_id()
    vehicle = (
        vehicles[vehicle_id]
        if vehicle_id is not None
        else max(instance.vehicles, key=lambda v: v.length * v.width * v.height)
    )

    t0 = time.perf_counter()
    cargos = list(instance.cargos)
    if method == "first_fit":
        random.Random(seed).shuffle(cargos)

        def packer(v: Vehicle, cs: Sequence[Cargo]) -> PackResult:
            return pack_first_fit(v, cs, support_ratio=support_ratio)
    else:

        def packer(v: Vehicle, cs: Sequence[Cargo]) -> PackResult:
            return pack_extreme_points(v, cs, support_ratio=support_ratio)

    loads, unassigned = pack_into_vehicles(instance, vehicle, cargos, packer)
    return Solution(
        instance_name=instance.name,
        loads=loads,
        unassigned=unassigned,
        algorithm=method,
        runtime_s=time.perf_counter() - t0,
        meta={"seed": seed, "support_ratio": support_ratio, "vehicle_type": vehicle.id},
    )
