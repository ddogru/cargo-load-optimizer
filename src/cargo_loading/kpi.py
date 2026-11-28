"""Key performance indicators (KPIs) of a loading plan, incl. the soft-constraint measures.

Rehandling and CoG deviation follow docs/PROBLEM_DEFINITION.md §6 exactly; the objective
module turns these numbers into a cost.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .geometry import TOL, overlap_xy, overlap_yz
from .models import Cargo, Instance
from .solution import LoadedVehicle, Placement, Solution

# ------------------------------------------------------------------------- rehandling


def _blocks(j: Placement, i: Placement, tol: float) -> bool:
    """Does parcel `j` have to be moved before parcel `i` can leave through the door?"""
    on_top = j.z >= i.z2 - tol and overlap_xy(i, j) > tol
    in_door_path = j.x >= i.x2 - tol and overlap_yz(i, j) > tol
    return on_top or in_door_path


def blocking_sets(instance: Instance, load: LoadedVehicle, tol: float = TOL) -> dict[int, set[str]]:
    """For every stop `s`, the set B_s of later-stop parcels that must be moved there.

    Starting from the parcels unloaded at `s`, we repeatedly add every later-stop parcel
    that blocks something already in the set (transitive closure): to move a blocker,
    whatever blocks *it* has to be moved first.
    """
    cargos = instance.cargo_by_id()
    items: list[tuple[Placement, Cargo]] = [
        (p, cargos[p.cargo_id]) for p in load.placements if p.cargo_id in cargos
    ]
    result: dict[int, set[str]] = {}
    for s in sorted({c.stop for _, c in items}):
        frontier = [p for p, c in items if c.stop == s]
        later = [(p, c) for p, c in items if c.stop > s]
        moved: set[str] = set()
        while frontier:
            new = [
                p
                for p, c in later
                if c.id not in moved and any(_blocks(p, f, tol) for f in frontier)
            ]
            moved.update(p.cargo_id for p in new)
            frontier = new
        result[s] = moved
    return result


def rehandling_count(instance: Instance, load: LoadedVehicle, tol: float = TOL) -> int:
    """Total number of parcel moves needed over the whole route (Σ_s |B_s|)."""
    return sum(len(b) for b in blocking_sets(instance, load, tol).values())


# ------------------------------------------------------------------- centre of gravity


def center_of_gravity(instance: Instance, load: LoadedVehicle) -> tuple[float, float, float] | None:
    """Weight-averaged centre of the parcels (box centres, uniform density assumed)."""
    cargos = instance.cargo_by_id()
    total = 0.0
    sx = sy = sz = 0.0
    for p in load.placements:
        c = cargos.get(p.cargo_id)
        if c is None:
            continue
        total += c.weight
        sx += c.weight * (p.x + p.length / 2)
        sy += c.weight * (p.y + p.width / 2)
        sz += c.weight * (p.z + p.height / 2)
    if total <= 0:
        return None
    return sx / total, sy / total, sz / total


def cog_deviation(instance: Instance, load: LoadedVehicle) -> float:
    """Normalised horizontal distance D_k ∈ [0, 1] between CoG and floor centre."""
    cog = center_of_gravity(instance, load)
    vehicle = instance.vehicle_by_id().get(load.vehicle_id)
    if cog is None or vehicle is None:
        return 0.0
    half_l, half_w = vehicle.length / 2, vehicle.width / 2
    dx = (cog[0] - half_l) / half_l
    dy = (cog[1] - half_w) / half_w
    return math.sqrt(dx * dx + dy * dy) / math.sqrt(2)


# ---------------------------------------------------------------------------- report


@dataclass
class VehicleKPI:
    uid: str
    vehicle_id: str
    n_cargos: int
    volume_utilization: float
    weight_utilization: float
    rehandling: int
    cog_deviation: float
    cog_height_ratio: float


@dataclass
class KPIReport:
    n_vehicles: int
    total_cost: float
    volume_utilization: float
    weight_utilization: float
    rehandling: int
    cog_deviation: float
    n_unassigned: int
    runtime_s: float
    per_vehicle: list[VehicleKPI] = field(default_factory=list)


def compute_kpis(instance: Instance, solution: Solution) -> KPIReport:
    """Compute all KPIs. Utilisations are fractions over the *used* vehicles."""
    cargos = instance.cargo_by_id()
    vehicles = instance.vehicle_by_id()
    per_vehicle: list[VehicleKPI] = []
    tot_cost = tot_cap_vol = tot_cap_kg = tot_vol = tot_kg = weighted_d = 0.0
    tot_rh = 0

    for load in solution.loads:
        v = vehicles.get(load.vehicle_id)
        if v is None:
            continue
        items = [cargos[p.cargo_id] for p in load.placements if p.cargo_id in cargos]
        vol = sum(c.length * c.width * c.height for c in items)
        kg = sum(c.weight for c in items)
        cap_vol = v.length * v.width * v.height
        rh = rehandling_count(instance, load)
        d = cog_deviation(instance, load)
        cog = center_of_gravity(instance, load)
        per_vehicle.append(
            VehicleKPI(
                uid=load.uid,
                vehicle_id=v.id,
                n_cargos=len(items),
                volume_utilization=vol / cap_vol if cap_vol else 0.0,
                weight_utilization=kg / v.max_payload if v.max_payload else 0.0,
                rehandling=rh,
                cog_deviation=d,
                cog_height_ratio=cog[2] / v.height if cog else 0.0,
            )
        )
        tot_cost += v.cost
        tot_cap_vol += cap_vol
        tot_cap_kg += v.max_payload
        tot_vol += vol
        tot_kg += kg
        tot_rh += rh
        weighted_d += kg * d

    return KPIReport(
        n_vehicles=len(per_vehicle),
        total_cost=tot_cost,
        volume_utilization=tot_vol / tot_cap_vol if tot_cap_vol else 0.0,
        weight_utilization=tot_kg / tot_cap_kg if tot_cap_kg else 0.0,
        rehandling=tot_rh,
        cog_deviation=weighted_d / tot_kg if tot_kg else 0.0,
        n_unassigned=len(solution.unassigned),
        runtime_s=solution.runtime_s,
        per_vehicle=per_vehicle,
    )
