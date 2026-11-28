"""Minimum-cost fleet selection with a repack/upgrade feedback loop (Phase 3).

The question "which vehicles do we send?" is answered in two layers:

1. **Fleet enumeration** (`cheapest_fleets`): a pure capacity argument. A fleet (how many
   vehicles of each type) can only work if its volume, discounted by an assumed
   achievable utilisation `fill`, covers the parcel volume and its payload covers the
   parcel weight. Among those fleets we want the cheapest. Real vehicle fleets have only a
   handful of types, so all candidate fleets can be listed exactly with a tiny DFS.
2. **Feedback loop** (`select_fleet_and_pack`): a fleet that is large enough on paper may
   still fail in 3D (parcels are not liquid: shapes, heights, the support and LIFO rules
   leave gaps). We therefore pack the cheapest fleet for real; if parcels are left over we
   learn from the attempt – the utilisation the packer actually reached – lower `fill`
   accordingly and try the next cheapest fleet. Starting at `fill = 1.0` means the first
   candidate is the cheapest fleet that satisfies the pure volume/weight lower bound, so
   the loop can never miss a cheaper plan by being pessimistic up front.

Alternatives considered:

- *Integer program for the fleet* (min Σ cost·n s.t. Σ vol·n·fill ≥ V, Σ payload·n ≥ W):
  this is exactly what the DFS solves, but a solver dependency and a black box for a
  problem with ≤ ~6 integer variables and tiny bounds is not worth it. The DFS also gives
  the *ranked list* of fleets, which the loop needs, for free.
- *Greedy "cheapest cost per m³ first"*: fast but not exact – e.g. two vans can be cheaper
  than one truck for a small load even though the truck is cheaper per m³.
- *Packing all types in parallel and keeping the best* (the Phase 2 approach generalised):
  ignores mixed fleets and costs one full packing per type per vehicle count.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from .models import Cargo, Instance, Vehicle
from .packing import PackResult
from .solution import LoadedVehicle

Packer = Callable[[Vehicle, Sequence[Cargo]], PackResult]

MIN_FILL = 0.05  # never assume less than 5 % utilisation (keeps the enumeration finite)


def fits_empty(cargo: Cargo, vehicle: Vehicle) -> bool:
    """Can the parcel fit alone in an empty vehicle (in some allowed orientation)?"""
    if cargo.height > vehicle.height or cargo.weight > vehicle.max_payload:
        return False
    dims = [(cargo.length, cargo.width)]
    if cargo.can_rotate:
        dims.append((cargo.width, cargo.length))
    return any(l_ <= vehicle.length and w_ <= vehicle.width for l_, w_ in dims)


# ------------------------------------------------------------------ fleet enumeration


@dataclass(frozen=True)
class Fleet:
    """A multiset of vehicles: `counts[i]` vehicles of type `types[i]`."""

    types: tuple[Vehicle, ...]
    counts: tuple[int, ...]

    @property
    def cost(self) -> float:
        return sum(v.cost * n for v, n in zip(self.types, self.counts, strict=True))

    @property
    def n_vehicles(self) -> int:
        return sum(self.counts)

    @property
    def volume(self) -> float:
        """Total inner volume in m³."""
        return sum(v.volume * n for v, n in zip(self.types, self.counts, strict=True))

    @property
    def payload(self) -> float:
        return sum(v.max_payload * n for v, n in zip(self.types, self.counts, strict=True))

    def as_dict(self) -> dict[str, int]:
        """Counts per type id, used types only, e.g. {"V1": 2}."""
        return {v.id: n for v, n in zip(self.types, self.counts, strict=True) if n}

    def vehicles(self) -> list[Vehicle]:
        """One entry per physical vehicle, largest volume first (the packing order)."""
        out = [v for v, n in zip(self.types, self.counts, strict=True) for _ in range(n)]
        return sorted(out, key=lambda v: (-v.volume, v.cost, v.id))


def _sort_key(f: Fleet) -> tuple:
    # Cost first, then fewer vehicles (fewer drivers, fewer stops to coordinate), then a
    # deterministic key: prefer counts on earlier-listed types. Rounding the cost keeps
    # float noise from reordering equal-cost fleets.
    return (round(f.cost, 6), f.n_vehicles, tuple(-n for n in f.counts))


def cheapest_fleets(
    vehicles: Sequence[Vehicle], volume: float, weight: float, fill: float = 1.0
) -> list[Fleet]:
    """All fleets whose `fill`-discounted volume covers `volume` (m³) and whose payload
    covers `weight` (kg), sorted by (cost, number of vehicles, deterministic key).

    Exact enumeration by depth-first search over the vehicle types:

    - the count of type t is bounded by what t alone would need,
      `ceil(max(V / (fill·vol_t), W / payload_t))`, and by `available` (None = unlimited);
      no minimal fleet ever uses more of one type than that;
    - as soon as a partial fleet covers the demand the search does not add further
      vehicles (adding one only raises the cost), which keeps the list short.

    With k types and bound b per type this visits at most (b+1)^k nodes – a few thousand
    for realistic fleets (≤ ~6 types).
    """
    if not 0 < fill <= 1:
        raise ValueError(f"fill must be in (0, 1], got {fill}")
    types = tuple(v for v in vehicles if v.available is None or v.available > 0)
    need_vol = volume / fill

    def bound(v: Vehicle) -> int:
        by_vol = need_vol / v.volume if v.volume > 0 else float("inf")
        by_kg = weight / v.max_payload if v.max_payload > 0 else float("inf")
        b = max(by_vol, by_kg)
        b = 0 if b == float("inf") else int(-(-b // 1))  # ceil; useless type -> 0
        return b if v.available is None else min(b, v.available)

    bounds = [bound(v) for v in types]
    eps = 1e-9
    found: list[Fleet] = []
    counts = [0] * len(types)

    def covered(vol: float, kg: float) -> bool:
        return vol >= need_vol - eps and kg >= weight - eps

    def dfs(i: int, vol: float, kg: float) -> None:
        if covered(vol, kg):
            found.append(Fleet(types, tuple(counts)))
            return
        if i == len(types):
            return
        v = types[i]
        for n in range(bounds[i] + 1):
            counts[i] = n
            dfs(i + 1, vol + n * v.volume, kg + n * v.max_payload)
            if covered(vol + n * v.volume, kg + n * v.max_payload):
                break  # more of this type only adds cost
        counts[i] = 0

    dfs(0, 0.0, 0.0)
    return sorted(found, key=_sort_key)


# ---------------------------------------------------------------------- feedback loop


def _shapes_fit(fleet: Fleet, cargos: Sequence[Cargo]) -> bool:
    """Feasibility cut: every parcel must fit alone in at least one vehicle of the fleet.

    A fleet that fails this cannot load everything whatever the packer does, so it is
    skipped without packing. Without the cut, such an attempt loads (almost) nothing,
    the measured fill collapses to the minimum and the next fleet is absurdly large.
    """
    used = [v for v, n in zip(fleet.types, fleet.counts, strict=True) if n]
    return all(any(fits_empty(c, v) for v in used) for c in cargos)


@dataclass
class FleetResult:
    loads: list[LoadedVehicle] = field(default_factory=list)
    unassigned: list[str] = field(default_factory=list)
    log: list[dict[str, Any]] = field(default_factory=list)
    fleet: dict[str, int] = field(default_factory=dict)  # vehicles used per type


def _pack_fleet(
    fleet: Fleet, cargos: Sequence[Cargo], packer: Packer
) -> tuple[list[LoadedVehicle], list[Cargo]]:
    """Fill the fleet's vehicles one after another, largest first."""
    loads: list[LoadedVehicle] = []
    remaining = list(cargos)
    per_type: dict[str, int] = {}
    for v in fleet.vehicles():
        if not remaining:
            break
        res = packer(v, remaining)
        if not res.placements:  # e.g. the rest is too tall for this type; try the next one
            continue
        per_type[v.id] = per_type.get(v.id, 0) + 1
        loads.append(LoadedVehicle(f"{v.id}#{per_type[v.id]}", v.id, res.placements))
        remaining = list(res.unplaced)
    return loads, remaining


def select_fleet_and_pack(
    instance: Instance,
    packer: Packer,
    *,
    cargos: Sequence[Cargo] | None = None,
    fill0: float = 1.0,
    shrink: float = 0.9,
    max_iter: int = 15,
) -> FleetResult:
    """Choose the cheapest fleet that the packer can actually fill, by trial and feedback.

    Steps:

    1. Demand: parcels that fit at least one vehicle type alone; their volume V and weight
       W. Parcels that fit no type are unassigned straight away.
    2. `fill = fill0` (1.0 = pure volume/weight lower bound).
    3. Take the cheapest fleet from `cheapest_fleets(..., fill)` that was not tried yet and
       in which every parcel fits at least one vehicle type (feasibility cut), and pack
       it: vehicles largest first, each one gets what the previous ones left over.
    4. All parcels loaded -> done. Otherwise lower the assumption to what the packer
       really achieved, `fill = max(MIN_FILL, min(fill·shrink, loaded volume / fleet
       volume))`, and go to 3. The `shrink` factor guarantees progress even when the
       achieved fill was close to the assumed one.
    5. After `max_iter` attempts, or when no untried fleet is left, return the attempt
       that loaded the most volume; its leftovers are unassigned.

    Why vehicles largest first: the packer loads in LIFO order (last stop first), so the
    first vehicle takes the late stops and every following vehicle a contiguous range of
    earlier stops. Putting the biggest vehicle first means the bulk goes into the vehicle
    with the most room and the small vehicles take the short tail of early stops; parcels
    that are too tall/long for the small types also get their chance in the big one first.

    If even the whole fleet cannot cover the demand (limited `available`), every available
    vehicle is used once and the overflow is unassigned.

    The returned `log` has one entry per attempt (iteration, fill, fleet counts, cost,
    loaded share, success) so a demo can show how the loop converged.
    """
    pool = list(instance.cargos if cargos is None else cargos)
    types = [v for v in instance.vehicles if v.available is None or v.available > 0]
    loadable = [c for c in pool if any(fits_empty(c, v) for v in types)]
    loadable_ids = {c.id for c in loadable}
    unloadable = [c.id for c in pool if c.id not in loadable_ids]
    volume = sum(c.volume for c in loadable)
    weight = sum(c.weight for c in loadable)
    result = FleetResult(unassigned=list(unloadable))
    if not loadable:
        return result

    by_id = instance.vehicle_by_id()
    fill = fill0
    tried: set[tuple[int, ...]] = set()
    best: tuple[float, float, list[LoadedVehicle], list[Cargo]] | None = None
    for it in range(1, max_iter + 1):
        candidates = cheapest_fleets(types, volume, weight, fill)
        if not candidates and not tried and all(v.available is not None for v in types):
            # Demand exceeds the whole fleet: send everything we have.
            candidates = [Fleet(tuple(types), tuple(v.available or 0 for v in types))]
        fleet = next(
            (f for f in candidates if f.counts not in tried and _shapes_fit(f, loadable)), None
        )
        if fleet is None:
            break
        tried.add(fleet.counts)

        loads, left = _pack_fleet(fleet, loadable, packer)
        left_ids = {c.id for c in left}
        loaded_vol = sum(c.volume for c in loadable if c.id not in left_ids)
        achieved = loaded_vol / fleet.volume if fleet.volume else 0.0
        success = not left
        result.log.append(
            {
                "iteration": it,
                "fill": round(fill, 4),
                "fleet": fleet.as_dict(),
                "cost": fleet.cost,
                "loaded_share": round(loaded_vol / volume, 4) if volume else 1.0,
                "success": success,
            }
        )
        used_cost = sum(by_id[lv.vehicle_id].cost for lv in loads)
        # Most volume wins; among equal volume the cheaper (actually used) vehicles.
        if best is None or (loaded_vol, -used_cost) > (best[0], best[1]):
            best = (loaded_vol, -used_cost, loads, left)
        if success:
            break
        fill = max(MIN_FILL, min(fill * shrink, achieved))

    if best is not None:
        _, _, loads, left = best
        result.loads = loads
        result.unassigned += [c.id for c in left]
        # Report the vehicles actually used: a planned vehicle can stay empty when the
        # ones before it already took everything.
        for lv in loads:
            result.fleet[lv.vehicle_id] = result.fleet.get(lv.vehicle_id, 0) + 1
    else:
        result.unassigned += [c.id for c in loadable]
    return result
