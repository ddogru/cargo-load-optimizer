"""Placement heuristics: every plan must pass the independent validator.

The validator is the judge; these tests never re-implement constraint checks themselves.
"""

from __future__ import annotations

import pytest

from cargo_loading.generator import DEFAULT_FLEET, generate_instance
from cargo_loading.kpi import compute_kpis, rehandling_count
from cargo_loading.models import Cargo, CargoKind, Instance, Vehicle
from cargo_loading.packing import lifo_order, pack_extreme_points, pack_first_fit
from cargo_loading.solution import LoadedVehicle, Solution
from cargo_loading.solver import solve
from cargo_loading.validator import validate

VAN = DEFAULT_FLEET[0]


@pytest.mark.parametrize("method", ["first_fit", "extreme_points"])
@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("vehicle_id", ["V1", None])
def test_solutions_are_valid_and_complete(method: str, seed: int, vehicle_id: str | None) -> None:
    """Both methods load every parcel and the validator finds no violation."""
    inst = generate_instance(n_cargos=80, n_stops=4, soft_ratio=0.15, seed=seed)
    sol = solve(inst, method, vehicle_id=vehicle_id, seed=seed)
    report = validate(inst, sol)
    assert report.is_valid, report.summary()
    assert sol.unassigned == []


@pytest.mark.parametrize("ratio", [0.5, 0.8, 1.0])
def test_support_ratio_parameter_is_respected(ratio: float) -> None:
    """Plans built with a support ratio pass the validator at that same ratio."""
    inst = generate_instance(n_cargos=60, seed=3)
    sol = solve(inst, "extreme_points", vehicle_id="V1", support_ratio=ratio)
    assert validate(inst, sol, support_ratio=ratio).is_valid


def test_lifo_order_loads_last_stop_first_and_soft_last() -> None:
    """Order: higher stop first; within a stop soft parcels come after rigid ones."""
    cs = [
        Cargo("a", 10, 10, 10, 1, stop=1),
        Cargo("b", 10, 10, 10, 1, stop=2, kind=CargoKind.SOFT, max_load_on_top=0),
        Cargo("c", 10, 10, 10, 1, stop=2),
        Cargo("d", 10, 10, 10, 1, stop=3),
    ]
    assert [c.id for c in lifo_order(cs)] == ["d", "c", "b", "a"]


def test_single_stop_per_wall_gives_zero_rehandling() -> None:
    """Identical boxes, three stops, ample space: EP keeps perfect LIFO (0 rehandling)."""
    cargos = [Cargo(f"C{i}", 50, 50, 50, 5, stop=1 + i % 3) for i in range(24)]
    inst = Instance("lifo", 3, cargos, [VAN])
    res = pack_extreme_points(VAN, cargos)
    assert not res.unplaced
    load = LoadedVehicle("V1#1", "V1", res.placements)
    assert validate(inst, Solution("lifo", [load])).is_valid
    assert rehandling_count(inst, load) == 0


def test_extreme_points_beats_baseline_on_rehandling() -> None:
    """Across seeds, LIFO-aware EP needs fewer rehandlings than random first-fit."""
    ep_total = ff_total = 0
    for seed in range(5):
        inst = generate_instance(n_cargos=120, n_stops=5, seed=seed)
        ep_total += compute_kpis(inst, solve(inst, "extreme_points", vehicle_id="V1")).rehandling
        ff_total += compute_kpis(
            inst, solve(inst, "first_fit", vehicle_id="V1", seed=seed)
        ).rehandling
    assert ep_total < ff_total


def test_heavy_box_is_not_put_on_fragile_box() -> None:
    """A fragile box (max 1 kg on top) never ends up under a 30 kg box."""
    fragile = Cargo("F", 100, 100, 50, 5, stop=1, fragile=True, max_load_on_top=1)
    heavy = Cargo("H", 100, 100, 50, 30, stop=1)
    v = Vehicle("T", "tiny", 100, 100, 100, 1000, 1)
    res = pack_first_fit(v, [fragile, heavy])
    # only one fits on the floor, the heavy one cannot go on the fragile one
    assert len(res.placements) == 1 and [c.id for c in res.unplaced] == ["H"]


def test_nothing_is_placed_on_soft_parcel() -> None:
    """A soft bag on the floor of a one-slot vehicle blocks stacking on it."""
    bag = Cargo("S", 100, 100, 50, 2, stop=1, kind=CargoKind.SOFT, max_load_on_top=0)
    box = Cargo("B", 100, 100, 50, 2, stop=1)
    v = Vehicle("T", "tiny", 100, 100, 100, 1000, 1)
    res = pack_first_fit(v, [bag, box])
    assert [c.id for c in res.unplaced] == ["B"]


def test_oversized_parcel_is_reported_unassigned() -> None:
    """A parcel larger than the vehicle is listed as unassigned, the rest is loaded."""
    big = Cargo("BIG", 1000, 50, 50, 5, stop=1, can_rotate=False)
    ok = Cargo("OK", 50, 50, 50, 5, stop=1)
    inst = Instance("x", 1, [big, ok], [VAN])
    sol = solve(inst, "extreme_points")
    assert sol.unassigned == ["BIG"]
    assert validate(inst, sol, allow_unassigned=True).is_valid


def test_fleet_limit_leaves_rest_unassigned() -> None:
    """With available=1 the solver opens one vehicle only; the overflow is unassigned."""
    v = Vehicle("T", "tiny", 100, 100, 50, 1000, 1, available=1)
    cargos = [Cargo(f"C{i}", 100, 100, 50, 1, stop=1) for i in range(3)]
    inst = Instance("x", 1, cargos, [v])
    sol = solve(inst, "extreme_points")
    assert len(sol.loads) == 1 and len(sol.unassigned) == 2
    assert validate(inst, sol, allow_unassigned=True).is_valid


def test_solve_is_deterministic() -> None:
    """Same instance and seed give the same plan (runtime aside)."""
    inst = generate_instance(n_cargos=50, seed=9)
    a, b = (solve(inst, "first_fit", seed=4) for _ in range(2))
    assert a.loads == b.loads


def test_unknown_method_raises() -> None:
    """Asking for a method that does not exist is an error, not a silent fallback."""
    with pytest.raises(ValueError):
        solve(generate_instance(n_cargos=3), "magic")
