"""Tests for the exact CP-SAT model (cargo_loading.exact).

Small hand-made instances with integer dimensions; every expected value is derived by hand
in the test's comments. x = 0 is the cab wall, x = L the rear door (stop 1 nearest the door).
"""

from __future__ import annotations

import pytest

pytest.importorskip("ortools")

from cargo_loading.exact import (  # noqa: E402
    blocking_pairs,
    cog_l1,
    gap,
    linear_objective,
    solve_exact,
)
from cargo_loading.generator import generate_instance  # noqa: E402
from cargo_loading.geometry import boxes_intersect, overlap_xy  # noqa: E402
from cargo_loading.kpi import rehandling_count  # noqa: E402
from cargo_loading.objective import ObjectiveConfig  # noqa: E402
from cargo_loading.solution import LoadedVehicle, Placement, Solution  # noqa: E402
from cargo_loading.solver import solve  # noqa: E402
from conftest import box, make_instance, soft, van  # noqa: E402

TL = 10  # time limit (s) for the tiny instances


def _placements(res):
    (lv,) = res.solution.loads
    return {p.cargo_id: p for p in lv.placements}


def _assert_ok(res, n):
    assert res.status == "OPTIMAL"
    assert res.valid is True
    assert res.solution is not None and len(res.solution.loads) == 1
    assert len(res.solution.loads[0].placements) == n
    assert res.solution.unassigned == []


# ------------------------------------------------------------------------- geometry


def test_two_boxes_side_by_side():
    """Two 50-cubes in a 100x50x50 vehicle are placed side by side without overlap."""
    inst = make_instance([box("A"), box("B")], [van(l=100, w=50, h=50)])
    res = solve_exact(inst, time_limit=TL)
    _assert_ok(res, 2)
    a, b = _placements(res).values()
    assert not boxes_intersect(a, b)
    assert {a.x, b.x} == {0, 50}


def test_cheapest_feasible_type_is_chosen():
    """A cheap van too short for a non-rotatable 80 cm box is skipped; otherwise it is used."""
    small = van("S", cost=500, l=50, w=100, h=100)
    big = van("B", cost=1000)
    long_box = box("A", l=80, w=40, h=40, can_rotate=False)
    res = solve_exact(make_instance([long_box], [big, small]), time_limit=TL)
    _assert_ok(res, 1)
    assert res.vehicle_id == "B"
    assert res.log[0]["vehicle"] == "S" and res.log[0]["status"] == "INFEASIBLE"

    res = solve_exact(make_instance([box("A", 40, 40, 40)], [big, small]), time_limit=TL)
    _assert_ok(res, 1)
    assert res.vehicle_id == "S"


def test_infeasible_payload():
    """Total weight above every type's payload -> INFEASIBLE, no solution."""
    inst = make_instance([box("A", weight=20)], [van("S", payload=10), van("B", payload=15)])
    res = solve_exact(inst, time_limit=TL)
    assert res.status == "INFEASIBLE"
    assert res.solution is None and res.z_lin is None and res.vehicle_id is None
    assert [e["status"] for e in res.log] == ["INFEASIBLE", "INFEASIBLE"]


def test_infeasible_volume():
    """Two 100-cubes cannot share one 100-cube vehicle -> INFEASIBLE."""
    inst = make_instance([box("A", 100, 100, 100), box("B", 100, 100, 100)])
    res = solve_exact(inst, time_limit=TL)
    assert res.status == "INFEASIBLE"
    assert res.solution is None


def test_rotation_used_when_allowed():
    """A 60x100 box fits a 100x60 floor only rotated: rotated when allowed."""
    inst = make_instance([box("A", 60, 100, 50)], [van(l=100, w=60, h=50)])
    res = solve_exact(inst, time_limit=TL)
    _assert_ok(res, 1)
    p = _placements(res)["A"]
    assert p.rotated is True
    assert (p.length, p.width) == (100, 60)


def test_rotation_forbidden_is_infeasible():
    """The same box with can_rotate=False cannot be loaded -> INFEASIBLE."""
    inst = make_instance([box("A", 60, 100, 50, can_rotate=False)], [van(l=100, w=60, h=50)])
    assert solve_exact(inst, time_limit=TL).status == "INFEASIBLE"


# ------------------------------------------------------------------- support / stacking


def _support_instance():
    # Vehicle 100x100x100. A: soft 100x100x50 (nothing may stand on it). B: rigid
    # 100x60x50 (non-rotatable). Heights force stacking; A must lie on B, so A's
    # supported share is (100*60)/(100*100) = 0.6.
    a = soft("A", 100, 100, 50)
    b = box("B", 100, 60, 50, can_rotate=False)
    return make_instance([a, b])


def test_support_ratio_satisfied():
    """Contact share 0.6 >= support_ratio 0.5 -> feasible, A stacked on B."""
    res = solve_exact(_support_instance(), support_ratio=0.5, time_limit=TL)
    _assert_ok(res, 2)
    pl = _placements(res)
    assert pl["B"].z == 0 and pl["A"].z == 50


def test_support_ratio_violated():
    """Contact share 0.6 < support_ratio 0.9 -> INFEASIBLE."""
    res = solve_exact(_support_instance(), support_ratio=0.9, time_limit=TL)
    assert res.status == "INFEASIBLE"


def test_nothing_on_soft():
    """Two soft 100x100x50 bags in a 100-cube must stack -> INFEASIBLE."""
    inst = make_instance([soft("A", 100, 100, 50), soft("B", 100, 100, 50)])
    assert solve_exact(inst, time_limit=TL).status == "INFEASIBLE"


def test_soft_on_rigid_is_feasible():
    """One rigid and one soft bag: the soft one goes on top of the rigid one."""
    inst = make_instance([soft("A", 100, 100, 50), box("B", 100, 100, 50)])
    res = solve_exact(inst, time_limit=TL)
    _assert_ok(res, 2)
    pl = _placements(res)
    assert pl["B"].z == 0 and pl["A"].z == 50


def test_two_rigid_boxes_stack():
    """Two rigid 100x100x50 boxes in a 100-cube stack -> feasible."""
    inst = make_instance([box("A", 100, 100, 50), box("B", 100, 100, 50)])
    res = solve_exact(inst, time_limit=TL)
    _assert_ok(res, 2)
    assert sorted(p.z for p in _placements(res).values()) == [0, 50]


def test_max_load_on_top_respected():
    """A 50 kg box never lies on a fragile box rated for 5 kg (200 cm floor: two options)."""
    fragile = box("F", 100, 100, 50, weight=5, fragile=True, max_load_on_top=5)
    heavy = box("H", 100, 100, 50, weight=50)
    inst = make_instance([fragile, heavy], [van(l=200, w=100, h=100)])
    res = solve_exact(inst, time_limit=TL)
    _assert_ok(res, 2)
    pl = _placements(res)
    f, h = pl["F"], pl["H"]
    assert not (h.z >= f.z2 and overlap_xy(f, h) > 0)


def test_max_load_on_top_infeasible():
    """Two fragile 50 kg boxes (cap 5 kg) that must stack in a 100-cube -> INFEASIBLE."""
    a = box("A", 100, 100, 50, weight=50, max_load_on_top=5)
    b = box("B", 100, 100, 50, weight=50, max_load_on_top=5)
    assert solve_exact(make_instance([a, b]), time_limit=TL).status == "INFEASIBLE"


# --------------------------------------------------------------------------- objective


def test_lifo_zero_blocking_pairs():
    """In a 200x50x50 vehicle the stop-1 box goes to the door side, so P = 0."""
    a = box("A", 100, 50, 50, stop=1, can_rotate=False)
    b = box("B", 100, 50, 50, stop=2, can_rotate=False)
    inst = make_instance([a, b], [van(l=200, w=50, h=50)])
    res = solve_exact(inst, time_limit=TL)
    _assert_ok(res, 2)
    pl = _placements(res)
    assert pl["A"].x == 100 and pl["B"].x == 0
    (lv,) = res.solution.loads
    assert blocking_pairs(inst, lv) == 0
    assert rehandling_count(inst, lv) == 0
    # equal weights, symmetric row -> D1 = 0, Z_lin = cost
    assert res.z_lin == pytest.approx(1000)


def test_cog_centred():
    """A full-width 100 cm box in a 200 cm vehicle is centred along x (D1 = 0)."""
    inst = make_instance([box("A", 100, 100, 50, can_rotate=False)], [van(l=200, w=100, h=100)])
    res = solve_exact(inst, time_limit=TL)
    _assert_ok(res, 1)
    assert _placements(res)["A"].x == 50
    assert cog_l1(inst, res.solution.loads[0]) == pytest.approx(0.0, abs=1e-9)
    assert res.z_lin == pytest.approx(1000)


@pytest.mark.parametrize(
    "inst",
    [
        make_instance(
            [box("A", 100, 50, 50, stop=1, weight=30), box("B", 100, 50, 50, stop=2)],
            [van(l=200, w=50, h=50)],
        ),
        make_instance([box("A", 100, 100, 50, can_rotate=False)], [van(l=200, w=100, h=100)]),
        make_instance([box("A", 60, 40, 30, weight=7), box("B", 30, 30, 30, weight=3, stop=2)]),
    ],
)
def test_bound_matches_objective(inst):
    """bound <= z_lin, and for OPTIMAL bound equals z_lin (rel. 1e-3)."""
    res = solve_exact(inst, time_limit=TL)
    assert res.valid is True
    assert res.bound <= res.z_lin + 1e-6
    if res.status == "OPTIMAL":
        assert res.bound == pytest.approx(res.z_lin, rel=1e-3)


def test_linear_objective_hand_computed():
    """Z_lin = cost + 20*P + beta*D1 (+ gamma per unassigned parcel) on a hand-made plan."""
    # Vehicle V 200x100x100, cost 1000; V2 cost 2000 -> beta = 0.1*1000 = 100, gamma = 2000.
    a = box("A", 100, 100, 50, weight=30, stop=1)
    b = box("B", 100, 100, 50, weight=10, stop=2)
    c = box("C", 10, 10, 10, weight=1)
    inst = make_instance([a, b, c], [van("V", l=200), van("V2", cost=2000, l=200)])
    # A at x=0, B (later stop) at x=100 in front of it towards the door -> P = 1.
    # cx = (30*50 + 10*150)/40 = 75 -> |75-100|/100 = 0.25; cy = 50 -> 0; D1 = 0.125.
    lv = LoadedVehicle("V#1", "V", [Placement.of(a, 0, 0, 0), Placement.of(b, 100, 0, 0)])
    sol = Solution("test", [lv])
    assert blocking_pairs(inst, lv) == 1
    assert cog_l1(inst, lv) == pytest.approx(0.125)
    assert linear_objective(inst, sol) == pytest.approx(1000 + 20 + 100 * 0.125)
    sol_un = Solution("test", [lv], unassigned=["C"])
    assert linear_objective(inst, sol_un) == pytest.approx(1032.5 + 2000)
    assert ObjectiveConfig().alpha == 20


def test_gap():
    """gap = (z - z_opt) / z_opt, and 0 when z_opt = 0."""
    assert gap(110, 100) == pytest.approx(0.1)
    assert gap(100, 100) == 0
    assert gap(5, 0) == 0.0


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_exact_not_worse_than_extreme_points(seed):
    """Exact Z_lin <= Extreme Points Z_lin on generated instances.

    Compared only when the exact status is OPTIMAL and the heuristic used one vehicle with
    nothing unassigned: the exact model is single-vehicle by design, so a multi-vehicle or
    partial heuristic plan is not in its search space.
    """
    inst = generate_instance(n_cargos=6, n_stops=3, seed=seed)
    heur = solve(inst, "extreme_points")
    res = solve_exact(inst, time_limit=TL)
    if res.solution is not None:
        assert res.valid is True
    if res.status != "OPTIMAL" or len(heur.loads) != 1 or heur.unassigned:
        pytest.skip(f"not comparable: exact {res.status}, heuristic {len(heur.loads)} vehicles")
    assert res.z_lin <= linear_objective(inst, heur) + 1e-6
