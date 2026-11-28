"""Fleet selection: exact enumeration of the cheapest fleets and the repack feedback loop.

Every plan is checked by the independent validator.
"""

from __future__ import annotations

import pytest

from cargo_loading.fleet import cheapest_fleets, select_fleet_and_pack
from cargo_loading.generator import generate_instance
from cargo_loading.models import Cargo, Instance, Vehicle
from cargo_loading.packing import pack_extreme_points
from cargo_loading.solver import solve
from cargo_loading.validator import validate

# 1 m³ van and a 3 m³ truck that is cheaper per m³ but dearer per trip.
VAN = Vehicle("VAN", "van", 100, 100, 100, max_payload=100, cost=1000)
TRUCK = Vehicle("TRK", "truck", 300, 100, 100, max_payload=1000, cost=2500)


def plan_cost(inst: Instance, sol) -> float:
    vehicles = inst.vehicle_by_id()
    return sum(vehicles[lv.vehicle_id].cost for lv in sol.loads)


# ----------------------------------------------------------------------- enumeration


def test_two_vans_beat_one_truck_when_volume_allows() -> None:
    """1.8 m³ fits two vans (2000 TL), which is cheaper than one truck (2500 TL)."""
    best = cheapest_fleets([VAN, TRUCK], volume=1.8, weight=0)[0]
    assert best.as_dict() == {"VAN": 2} and best.cost == 2000


def test_truck_wins_for_larger_volume() -> None:
    """2.5 m³ needs three vans (3000 TL); one truck (2500 TL) is cheaper."""
    assert cheapest_fleets([VAN, TRUCK], volume=2.5, weight=0)[0].as_dict() == {"TRK": 1}


def test_available_limit_is_respected() -> None:
    """With only one van available the two-van fleet is impossible; the truck is chosen."""
    van1 = Vehicle("VAN", "van", 100, 100, 100, 100, 1000, available=1)
    fleets = cheapest_fleets([van1, TRUCK], volume=1.8, weight=0)
    assert fleets[0].as_dict() == {"TRK": 1}
    assert all(f.as_dict().get("VAN", 0) <= 1 for f in fleets)


def test_payload_can_decide_the_fleet() -> None:
    """0.5 m³ fits one van, but 150 kg exceeds its 100 kg payload: two vans are needed."""
    assert cheapest_fleets([VAN, TRUCK], volume=0.5, weight=0)[0].as_dict() == {"VAN": 1}
    assert cheapest_fleets([VAN, TRUCK], volume=0.5, weight=150)[0].as_dict() == {"VAN": 2}


def test_fleets_are_sorted_and_cover_demand() -> None:
    """Sorted by cost, then vehicle count; every listed fleet covers volume and weight."""
    fleets = cheapest_fleets([VAN, TRUCK], volume=4.2, weight=300, fill=0.8)
    keys = [(f.cost, f.n_vehicles) for f in fleets]
    assert keys == sorted(keys) and len(fleets) > 1
    assert all(f.volume * 0.8 >= 4.2 - 1e-9 and f.payload >= 300 for f in fleets)


def test_lower_fill_needs_more_capacity() -> None:
    """Assuming only 50 % utilisation doubles the volume the fleet must offer."""
    assert cheapest_fleets([VAN, TRUCK], volume=0.9, weight=0, fill=1.0)[0].as_dict() == {"VAN": 1}
    assert cheapest_fleets([VAN, TRUCK], volume=0.9, weight=0, fill=0.5)[0].as_dict() == {"VAN": 2}


# --------------------------------------------------------------------- feedback loop


def test_loop_upgrades_when_tall_parcels_cannot_stack() -> None:
    """Six 60 cm tall parcels (0.9 m³) fit one van on paper, but only 4 fit on its floor."""
    truck = Vehicle("TRK", "truck", 200, 100, 100, max_payload=1000, cost=1800)
    van = Vehicle("VAN", "van", 100, 100, 100, max_payload=1000, cost=1000)
    cargos = [Cargo(f"T{i}", 50, 50, 60, 5, stop=1 + i % 2) for i in range(6)]
    inst = Instance("tall", 2, cargos, [van, truck])
    sol = solve(inst, "extreme_points")
    log = sol.meta["fleet_log"]
    assert len(log) > 1 and log[0]["fleet"] == {"VAN": 1} and not log[0]["success"]
    assert log[-1]["success"] and sol.meta["fleet"] == {"TRK": 1}
    assert sol.unassigned == [] and validate(inst, sol).is_valid


def test_loop_upgrades_for_long_non_rotatable_parcels() -> None:
    """150 cm long parcels that may not rotate do not fit the 100 cm van: the van-only
    fleet is cut without packing and the first attempt already uses the truck."""
    cargos = [Cargo(f"L{i}", 150, 50, 50, 5, stop=1, can_rotate=False) for i in range(2)]
    inst = Instance("long", 1, cargos, [VAN, TRUCK])
    sol = solve(inst, "extreme_points")
    assert [e["fleet"] for e in sol.meta["fleet_log"]] == [{"TRK": 1}]
    assert sol.meta["fleet"] == {"TRK": 1}
    assert sol.unassigned == [] and validate(inst, sol).is_valid


def test_loop_returns_best_attempt_when_iterations_run_out() -> None:
    """With max_iter=1 and an infeasible first fleet, the partial plan is returned."""
    van = Vehicle("VAN", "van", 100, 100, 100, max_payload=1000, cost=1000)
    cargos = [Cargo(f"T{i}", 50, 50, 60, 5, stop=1) for i in range(6)]
    inst = Instance("tall", 1, cargos, [van])
    res = select_fleet_and_pack(inst, pack_extreme_points, max_iter=1)
    assert len(res.log) == 1 and len(res.unassigned) == 2
    assert res.fleet == {"VAN": 1}


def test_vehicle_uids_are_numbered_per_type() -> None:
    """Uids look like "VAN#1", "VAN#2", counted separately for each type."""
    cargos = [Cargo(f"C{i}", 100, 100, 100, 5, stop=1) for i in range(5)]
    inst = Instance("uids", 1, cargos, [VAN, TRUCK])
    sol = solve(inst, "extreme_points")
    assert sorted(lv.uid for lv in sol.loads) == ["TRK#1", "VAN#1", "VAN#2"]
    assert validate(inst, sol).is_valid


@pytest.mark.parametrize("strategy", ["individual", "zone", "virtual"])
def test_soft_strategy_is_passed_through(strategy: str) -> None:
    """Every soft-parcel strategy gives a valid complete plan and is recorded in meta."""
    inst = generate_instance(n_cargos=60, soft_ratio=0.25, seed=2)
    sol = solve(inst, "extreme_points", soft_strategy=strategy)
    assert sol.meta["soft_strategy"] == strategy
    assert sol.unassigned == [] and validate(inst, sol).is_valid


def test_unknown_soft_strategy_raises() -> None:
    """A misspelt strategy is an error, not a silent fallback."""
    with pytest.raises(ValueError):
        solve(generate_instance(n_cargos=3), soft_strategy="magic")


@pytest.mark.parametrize("method", ["first_fit", "extreme_points"])
@pytest.mark.parametrize(("seed", "n"), [(0, 60), (1, 100), (2, 150), (3, 80), (4, 120)])
def test_generated_plans_valid_and_not_dearer_than_largest_only(
    method: str, seed: int, n: int
) -> None:
    """Fleet selection gives complete valid plans costing at most the largest-type plan."""
    inst = generate_instance(n_cargos=n, seed=seed)
    sol = solve(inst, method, seed=seed)
    assert sol.unassigned == [] and validate(inst, sol).is_valid
    largest = max(inst.vehicles, key=lambda v: v.volume)
    base = solve(inst, method, vehicle_id=largest.id, seed=seed)
    assert plan_cost(inst, sol) <= plan_cost(inst, base)
