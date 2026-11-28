"""Tests for the KPIs: rehandling (section 6.1), CoG deviation (6.2) and the KPI report (8).

Vehicle: 100 x 100 x 100 cm, x = 0 is the cab wall, x = 100 the rear door. Stop 1 is
unloaded first, so in perfect LIFO order it sits closest to the door.
"""

from __future__ import annotations

import math

import pytest

from cargo_loading.kpi import (
    KPIReport,
    blocking_sets,
    center_of_gravity,
    cog_deviation,
    compute_kpis,
    rehandling_count,
)
from cargo_loading.solution import Placement
from conftest import box, load, make_instance, make_solution, van


def nonempty(sets: dict[int, set[str]]) -> dict[int, set[str]]:
    """Drop stops with an empty blocking set (the API allows either)."""
    return {s: set(b) for s, b in sets.items() if b}


# --------------------------------------------------------------------------- rehandling


def test_perfect_lifo_has_zero_rehandling() -> None:
    """Later stops toward the cab, earlier stops toward the door: rehandling = 0."""
    s2 = box("S2", stop=2)
    s1 = box("S1", stop=1)
    inst = make_instance([s1, s2])
    lv = load([Placement.of(s2, 0, 0, 0), Placement.of(s1, 50, 0, 0)])
    assert rehandling_count(inst, lv) == 0
    assert nonempty(blocking_sets(inst, lv)) == {}


def test_blocker_on_top_case_a() -> None:
    """A later-stop parcel standing on an earlier-stop parcel blocks it (case a)."""
    s1 = box("S1", stop=1)
    s2 = box("S2", stop=2)
    inst = make_instance([s1, s2])
    lv = load([Placement.of(s1, 50, 0, 0), Placement.of(s2, 50, 0, 50)])
    assert rehandling_count(inst, lv) == 1
    assert nonempty(blocking_sets(inst, lv)) == {1: {"S2"}}


def test_blocker_on_top_without_contact_still_blocks() -> None:
    """Case a only needs z_j >= z_i + h_i and footprint overlap, not direct contact."""
    s1 = box("S1", stop=1, h=20)
    s3 = box("S3", stop=1, h=20)  # same stop, sits between them
    s2 = box("S2", stop=2, h=20)
    inst = make_instance([s1, s2, s3])
    lv = load(
        [Placement.of(s1, 50, 0, 0), Placement.of(s3, 50, 0, 20), Placement.of(s2, 50, 0, 40)]
    )
    assert nonempty(blocking_sets(inst, lv)) == {1: {"S2"}}


def test_blocker_toward_door_case_b() -> None:
    """A later-stop parcel between an earlier-stop parcel and the door blocks it (case b)."""
    s1 = box("S1", stop=1)
    s2 = box("S2", stop=2)
    inst = make_instance([s1, s2])
    lv = load([Placement.of(s1, 0, 0, 0), Placement.of(s2, 50, 0, 0)])
    assert rehandling_count(inst, lv) == 1
    assert nonempty(blocking_sets(inst, lv)) == {1: {"S2"}}


def test_case_b_with_gap_still_blocks() -> None:
    """Case b holds whenever x_j >= x_i + l_i, even with free space in between."""
    s1 = box("S1", stop=1, l=20)
    s2 = box("S2", stop=2, l=20)
    inst = make_instance([s1, s2])
    lv = load([Placement.of(s1, 0, 0, 0), Placement.of(s2, 80, 0, 0)])
    assert rehandling_count(inst, lv) == 1


def test_same_stop_parcels_never_count() -> None:
    """Parcels of the same stop blocking each other cost nothing (unloaded anyway)."""
    a = box("A", stop=1)
    b = box("B", stop=1)
    c = box("C", stop=1)
    inst = make_instance([a, b, c])
    lv = load([Placement.of(a, 0, 0, 0), Placement.of(b, 50, 0, 0), Placement.of(c, 0, 0, 50)])
    assert rehandling_count(inst, lv) == 0


def test_earlier_stop_parcel_never_blocks_later_one() -> None:
    """A parcel of an earlier stop in front of a later-stop parcel is not a blocker."""
    s1 = box("S1", stop=1)
    s2 = box("S2", stop=2)
    inst = make_instance([s1, s2])
    # S1 toward the door and on top of nothing; S2 behind it: perfect LIFO
    lv = load([Placement.of(s2, 0, 0, 0), Placement.of(s1, 50, 0, 0)])
    assert rehandling_count(inst, lv) == 0


def test_transitive_closure() -> None:
    """A parcel blocking a blocker must be moved too, even if it does not block directly."""
    i = box("I", stop=1, l=30)
    j = box("J", stop=2, l=30)
    k = box("K", stop=3, l=30)
    inst = make_instance([i, j, k])
    lv = load(
        [
            Placement.of(i, 0, 0, 0),  # x 0..30, z 0..50
            Placement.of(j, 30, 0, 0),  # toward the door of I (case b)
            Placement.of(k, 30, 0, 50),  # on top of J; no y-z overlap with I, no x overlap
        ]
    )
    sets = nonempty(blocking_sets(inst, lv))
    assert sets == {1: {"J", "K"}, 2: {"K"}}
    assert rehandling_count(inst, lv) == 3


def test_parcel_beside_does_not_block() -> None:
    """A later-stop parcel closer to the door but with no y-z overlap does not block."""
    s1 = box("S1", stop=1)
    s2 = box("S2", stop=2)
    inst = make_instance([s1, s2])
    lv = load([Placement.of(s1, 0, 0, 0), Placement.of(s2, 50, 50, 0)])
    assert rehandling_count(inst, lv) == 0


def test_yz_projections_only_touching_do_not_block() -> None:
    """Zero-area y-z overlap (projections only touch at z = 50) is not blocking."""
    s1 = box("S1", stop=1)
    s2 = box("S2", stop=2)
    inst = make_instance([s1, s2])
    # S2 toward the door and higher up: S1 spans z 0..50, S2 spans z 50..100
    lv = load([Placement.of(s1, 0, 0, 0), Placement.of(s2, 50, 0, 50)])
    assert nonempty(blocking_sets(inst, lv)) == {}


def test_multi_stop_sum() -> None:
    """Fully reversed order of 3 stops in one row: |B_1| + |B_2| = 2 + 1 = 3."""
    s1 = box("S1", stop=1, l=30)
    s2 = box("S2", stop=2, l=30)
    s3 = box("S3", stop=3, l=30)
    inst = make_instance([s1, s2, s3])
    lv = load([Placement.of(s1, 0, 0, 0), Placement.of(s2, 30, 0, 0), Placement.of(s3, 60, 0, 0)])
    assert nonempty(blocking_sets(inst, lv)) == {1: {"S2", "S3"}, 2: {"S3"}}
    assert rehandling_count(inst, lv) == 3


def test_rehandling_summed_over_vehicles() -> None:
    """compute_kpis sums rehandling over all vehicles."""
    cargos = [box("A1", stop=1), box("A2", stop=2), box("B1", stop=1), box("B2", stop=2)]
    a1, a2, b1, b2 = cargos
    inst = make_instance(cargos)
    sol = make_solution(
        load([Placement.of(a1, 0, 0, 0), Placement.of(a2, 50, 0, 0)], uid="V#1"),
        load([Placement.of(b1, 0, 0, 0), Placement.of(b2, 0, 0, 50)], uid="V#2"),
    )
    rep = compute_kpis(inst, sol)
    assert rep.rehandling == 2
    assert [v.rehandling for v in rep.per_vehicle] == [1, 1]


# --------------------------------------------------------------------------- CoG


def test_centred_load_has_zero_deviation() -> None:
    """A box centred on the floor gives CoG (L/2, W/2, h/2) and D = 0."""
    a = box("A", l=20, w=20, h=20)
    inst = make_instance([a])
    lv = load([Placement.of(a, 40, 40, 0)])
    assert center_of_gravity(inst, lv) == pytest.approx((50, 50, 10))
    assert cog_deviation(inst, lv) == pytest.approx(0.0)


def test_off_centre_load_hand_computed() -> None:
    """Weights 30 kg at (10,10) and 10 kg at (90,90): CoG (30,30), D = 0.4."""
    a = box("A", l=20, w=20, h=20, weight=30)
    b = box("B", l=20, w=20, h=20, weight=10)
    inst = make_instance([a, b])
    lv = load([Placement.of(a, 0, 0, 0), Placement.of(b, 80, 80, 0)])
    assert center_of_gravity(inst, lv) == pytest.approx((30, 30, 10))
    # dx = dy = (30 - 50) / 50 = -0.4 -> sqrt(0.16 + 0.16) / sqrt(2) = 0.4
    assert cog_deviation(inst, lv) == pytest.approx(0.4)


def test_off_centre_in_one_axis_only() -> None:
    """CoG at (10, 50): D = 0.8 / sqrt(2)."""
    a = box("A", l=20, w=20, h=20)
    inst = make_instance([a])
    lv = load([Placement.of(a, 0, 40, 0)])
    assert cog_deviation(inst, lv) == pytest.approx(0.8 / math.sqrt(2))


def test_cog_uses_rotated_dimensions() -> None:
    """The box centre is computed from the placed (rotated) dimensions."""
    a = box("A", l=40, w=20, h=20)
    inst = make_instance([a])
    lv = load([Placement.of(a, 0, 0, 0, rotated=True)])  # placed 20 x 40
    assert center_of_gravity(inst, lv) == pytest.approx((10, 20, 10))


def test_empty_vehicle_cog() -> None:
    """An empty vehicle has no CoG (None) and D = 0."""
    inst = make_instance([box("A")])
    lv = load([])
    assert center_of_gravity(inst, lv) is None
    assert cog_deviation(inst, lv) == 0.0


def test_cog_deviation_weight_averaged_across_vehicles() -> None:
    """D = sum W_k D_k / sum W_k: 30 kg at D=0 and 10 kg at D=0.8 give D = 0.2."""
    a = box("A", l=20, w=20, h=20, weight=30)
    b = box("B", l=20, w=20, h=20, weight=10)
    inst = make_instance([a, b])
    sol = make_solution(
        load([Placement.of(a, 40, 40, 0)], uid="V#1"),
        load([Placement.of(b, 0, 0, 0)], uid="V#2"),  # centre (10,10) -> D = 0.8
    )
    rep = compute_kpis(inst, sol)
    assert [v.cog_deviation for v in rep.per_vehicle] == pytest.approx([0.0, 0.8])
    assert rep.cog_deviation == pytest.approx(0.2)


# --------------------------------------------------------------------------- KPI report


def test_kpi_report_single_vehicle() -> None:
    """Utilisations, cost, counts and runtime for one vehicle with one box."""
    a = box("A", l=50, w=50, h=50, weight=250)
    b = box("B")
    inst = make_instance([a, b], [van("V", cost=1000), van("BIG", cost=5000)])
    sol = make_solution(load([Placement.of(a, 0, 0, 0)]), unassigned=["B"])
    rep = compute_kpis(inst, sol)
    assert isinstance(rep, KPIReport)
    assert rep.n_vehicles == 1
    assert rep.total_cost == pytest.approx(1000)  # unused BIG type costs nothing
    assert rep.volume_utilization == pytest.approx(0.125)
    assert rep.weight_utilization == pytest.approx(0.25)
    assert rep.n_unassigned == 1
    assert rep.runtime_s == pytest.approx(1.5)
    assert rep.rehandling == 0
    (pv,) = rep.per_vehicle
    assert pv.uid == "V#1"
    assert pv.vehicle_id == "V"
    assert pv.n_cargos == 1
    assert pv.volume_utilization == pytest.approx(0.125)
    assert pv.weight_utilization == pytest.approx(0.25)
    assert pv.cog_height_ratio == pytest.approx(0.25)  # c_z = 25 of H = 100


def test_kpi_report_two_vehicles_aggregates_over_used_capacity() -> None:
    """Fleet utilisation is total loaded / total capacity of used vehicles; cost is summed."""
    a = box("A", l=100, w=100, h=50, weight=500)  # half of small van
    b = box("B", l=50, w=50, h=50, weight=200)
    small = van("S", cost=1000)
    big = van("B", cost=3000, l=200, payload=2000)  # 200 x 100 x 100
    inst = make_instance([a, b], [small, big])
    sol = make_solution(
        load([Placement.of(a, 0, 0, 0)], uid="S#1", vehicle_id="S"),
        load([Placement.of(b, 0, 0, 0)], uid="B#1", vehicle_id="B"),
    )
    rep = compute_kpis(inst, sol)
    assert rep.n_vehicles == 2
    assert rep.total_cost == pytest.approx(4000)
    # volume: (500k + 125k) / (1M + 2M) cm3
    assert rep.volume_utilization == pytest.approx(625_000 / 3_000_000)
    assert rep.weight_utilization == pytest.approx(700 / 3000)
    assert rep.n_unassigned == 0
