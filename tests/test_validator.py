"""Tests for the hard constraints H0-H7 (docs/PROBLEM_DEFINITION.md, section 5).

Each rule gets at least one failing case and the nearest valid boundary case. Vehicle in
all tests: 100 x 100 x 100 cm, payload 1000 kg (see conftest.py).
"""

from __future__ import annotations

import pytest

from cargo_loading.solution import Placement
from cargo_loading.validator import ValidationReport, ViolationCode, validate
from conftest import box, load, make_instance, make_solution, soft, van

V = ViolationCode


def check(cargos, placements, vehicles=None, **kw) -> ValidationReport:
    """Validate a single-vehicle plan holding `placements`."""
    inst = make_instance(cargos, vehicles)
    return validate(inst, make_solution(load(placements)), **kw)


# --------------------------------------------------------------------------- report basics


def test_violation_code_values_are_lowercase_names() -> None:
    """All 13 spec codes exist and every value is the lowercase of its name."""
    for code in ViolationCode:
        assert code.value == code.name.lower()
    spec_codes = {
        "UNKNOWN_CARGO", "DUPLICATE_CARGO", "UNASSIGNED_CARGO", "UNKNOWN_VEHICLE",
        "FLEET_LIMIT", "DIMENSION_MISMATCH", "ROTATION_NOT_ALLOWED", "OUT_OF_BOUNDS",
        "OVERLAP", "INSUFFICIENT_SUPPORT", "PAYLOAD_EXCEEDED", "LOAD_ON_TOP_EXCEEDED",
        "SOFT_LOADED_ON_TOP",
    }  # fmt: skip
    assert spec_codes <= {c.name for c in ViolationCode}


def test_simple_valid_plan_has_no_violations() -> None:
    """A single box on the floor inside the vehicle is valid."""
    a = box("A")
    rep = check([a], [Placement.of(a, 0, 0, 0)])
    assert rep.is_valid
    assert rep.violations == []
    assert rep.codes() == set()
    assert rep.count(V.OVERLAP) == 0


def test_floor_parcel_has_full_support_and_no_load() -> None:
    """A parcel at z = 0 reports support ratio 1.0 and load on top 0."""
    a = box("A")
    rep = check([a], [Placement.of(a, 0, 0, 0)])
    assert rep.support_ratio["A"] == pytest.approx(1.0)
    assert rep.load_on_top["A"] == pytest.approx(0.0)


def test_count_counts_each_violation() -> None:
    """count(code) returns how many violations of that code were found."""
    a, b = box("A"), box("B")
    rep = check([a, b], [Placement.of(a, -1, 0, 0), Placement.of(b, 0, 0, 60)])
    assert rep.count(V.OUT_OF_BOUNDS) == 2
    assert not rep.is_valid


# --------------------------------------------------------------------------- H0 bookkeeping


def test_unknown_cargo() -> None:
    """A placement whose cargo_id is not in the instance is UNKNOWN_CARGO."""
    a = box("A")
    ghost = Placement("GHOST", 50, 50, 0, 10, 10, 10)
    rep = check([a], [Placement.of(a, 0, 0, 0), ghost])
    assert V.UNKNOWN_CARGO in rep.codes()


def test_duplicate_cargo_in_two_vehicles() -> None:
    """The same parcel placed in two vehicles is DUPLICATE_CARGO."""
    a = box("A")
    inst = make_instance([a])
    sol = make_solution(
        load([Placement.of(a, 0, 0, 0)], uid="V#1"), load([Placement.of(a, 0, 0, 0)], uid="V#2")
    )
    assert V.DUPLICATE_CARGO in validate(inst, sol).codes()


def test_duplicate_cargo_twice_in_same_vehicle() -> None:
    """The same parcel placed twice in one vehicle is DUPLICATE_CARGO."""
    a = box("A")
    rep = check([a], [Placement.of(a, 0, 0, 0), Placement.of(a, 50, 50, 0)])
    assert V.DUPLICATE_CARGO in rep.codes()


def test_placed_and_listed_unassigned_is_duplicate() -> None:
    """A parcel both placed and listed as unassigned appears twice: DUPLICATE_CARGO."""
    a = box("A")
    inst = make_instance([a])
    sol = make_solution(load([Placement.of(a, 0, 0, 0)]), unassigned=["A"])
    assert V.DUPLICATE_CARGO in validate(inst, sol, allow_unassigned=True).codes()


def test_unassigned_is_violation_by_default() -> None:
    """A parcel listed in `unassigned` is UNASSIGNED_CARGO when allow_unassigned=False."""
    a, b = box("A"), box("B")
    inst = make_instance([a, b])
    sol = make_solution(load([Placement.of(a, 0, 0, 0)]), unassigned=["B"])
    rep = validate(inst, sol)
    assert rep.codes() == {V.UNASSIGNED_CARGO}


def test_unassigned_allowed_when_flag_set() -> None:
    """A parcel listed in `unassigned` is fine when allow_unassigned=True."""
    a, b = box("A"), box("B")
    inst = make_instance([a, b])
    sol = make_solution(load([Placement.of(a, 0, 0, 0)]), unassigned=["B"])
    assert validate(inst, sol, allow_unassigned=True).is_valid


def test_missing_parcel_is_unassigned_violation() -> None:
    """A parcel neither placed nor listed is UNASSIGNED_CARGO (default flag)."""
    a, b = box("A"), box("B")
    rep = check([a, b], [Placement.of(a, 0, 0, 0)])
    assert V.UNASSIGNED_CARGO in rep.codes()


def test_missing_parcel_invalid_even_if_unassigned_allowed() -> None:
    """A parcel that appears nowhere breaks 'exactly once' even with allow_unassigned=True."""
    a, b = box("A"), box("B")
    rep = check([a, b], [Placement.of(a, 0, 0, 0)], allow_unassigned=True)
    assert not rep.is_valid


def test_unknown_vehicle_type() -> None:
    """A loaded vehicle whose vehicle_id is not in the instance is UNKNOWN_VEHICLE."""
    a = box("A")
    inst = make_instance([a])
    sol = make_solution(load([Placement.of(a, 0, 0, 0)], vehicle_id="NOPE"))
    assert V.UNKNOWN_VEHICLE in validate(inst, sol).codes()


def _two_vehicle_plan(available):
    a, b = box("A"), box("B")
    inst = make_instance([a, b], [van(available=available)])
    sol = make_solution(
        load([Placement.of(a, 0, 0, 0)], uid="V#1"), load([Placement.of(b, 0, 0, 0)], uid="V#2")
    )
    return validate(inst, sol)


def test_fleet_limit_exceeded() -> None:
    """Using two vehicles of a type with available=1 is FLEET_LIMIT."""
    assert V.FLEET_LIMIT in _two_vehicle_plan(1).codes()


def test_fleet_limit_exactly_reached() -> None:
    """Using exactly `available` vehicles of a type is fine."""
    assert _two_vehicle_plan(2).is_valid


def test_fleet_unlimited_when_available_none() -> None:
    """available=None means an unlimited number of vehicles of that type."""
    assert _two_vehicle_plan(None).is_valid


def test_dimension_mismatch_wrong_length() -> None:
    """Placed dimensions different from the parcel's dimensions are DIMENSION_MISMATCH."""
    a = box("A", l=50, w=40, h=30)
    p = Placement("A", 0, 0, 0, 45, 40, 30, False)
    assert V.DIMENSION_MISMATCH in check([a], [p]).codes()


def test_dimension_mismatch_wrong_height() -> None:
    """A placed height different from the parcel height (tipping) is DIMENSION_MISMATCH."""
    a = box("A", l=50, w=40, h=30)
    p = Placement("A", 0, 0, 0, 50, 30, 40, False)
    assert V.DIMENSION_MISMATCH in check([a], [p]).codes()


def test_dimension_mismatch_rotated_flag_but_not_swapped() -> None:
    """rotated=True with length/width not swapped is DIMENSION_MISMATCH."""
    a = box("A", l=50, w=40, h=30)
    p = Placement("A", 0, 0, 0, 50, 40, 30, True)
    assert V.DIMENSION_MISMATCH in check([a], [p]).codes()


def test_rotated_placement_with_swapped_dims_is_valid() -> None:
    """rotated=True with length/width swapped is valid for a rotatable parcel."""
    a = box("A", l=50, w=40, h=30)
    rep = check([a], [Placement.of(a, 0, 0, 0, rotated=True)])
    assert rep.is_valid


# --------------------------------------------------------------------------- H7 rotation


def test_rotation_not_allowed() -> None:
    """rotated=True on a parcel with can_rotate=False is ROTATION_NOT_ALLOWED."""
    a = box("A", l=50, w=40, h=30, can_rotate=False)
    rep = check([a], [Placement.of(a, 0, 0, 0, rotated=True)])
    assert V.ROTATION_NOT_ALLOWED in rep.codes()


def test_unrotated_non_rotatable_is_valid() -> None:
    """rotated=False on a parcel with can_rotate=False is fine."""
    a = box("A", l=50, w=40, h=30, can_rotate=False)
    assert check([a], [Placement.of(a, 0, 0, 0)]).is_valid


# --------------------------------------------------------------------------- H1 bounds


@pytest.mark.parametrize(
    ("x", "y", "z"),
    [(-1, 0, 0), (0, -1, 0), (0, 0, -1), (51, 0, 0), (0, 51, 0), (0, 0, 51)],
    ids=["neg-x", "neg-y", "neg-z", "past-L", "past-W", "past-H"],
)
def test_out_of_bounds(x, y, z) -> None:
    """A parcel sticking out of the vehicle on any axis/side is OUT_OF_BOUNDS."""
    a = box("A")  # 50 x 50 x 50 in a 100 cube
    assert V.OUT_OF_BOUNDS in check([a], [Placement.of(a, x, y, z)]).codes()


def test_parcel_flush_with_far_walls_is_in_bounds() -> None:
    """x + l = L, y + w = W (and z = 0) exactly is inside the vehicle."""
    a = box("A")
    assert check([a], [Placement.of(a, 50, 50, 0)]).is_valid


def test_parcel_reaching_roof_exactly_is_in_bounds() -> None:
    """z + h = H exactly is inside the vehicle."""
    a = box("A", l=100, w=100, h=50)
    b = box("B", l=100, w=100, h=50)
    rep = check([a, b], [Placement.of(a, 0, 0, 0), Placement.of(b, 0, 0, 50)])
    assert V.OUT_OF_BOUNDS not in rep.codes()
    assert rep.is_valid


def test_out_of_bounds_within_tolerance_is_ok() -> None:
    """Exceeding a wall by less than tol is not OUT_OF_BOUNDS."""
    a = box("A")
    assert check([a], [Placement.of(a, 50 + 1e-7, 0, 0)]).is_valid


# --------------------------------------------------------------------------- H2 overlap


def test_overlap() -> None:
    """Two boxes sharing volume in the same vehicle is OVERLAP."""
    a, b = box("A"), box("B")
    rep = check([a, b], [Placement.of(a, 0, 0, 0), Placement.of(b, 25, 25, 0)])
    assert V.OVERLAP in rep.codes()
    ov = [v for v in rep.violations if v.code is V.OVERLAP]
    assert set(ov[0].cargo_ids) == {"A", "B"}


def test_touching_faces_are_not_overlap() -> None:
    """Boxes sharing only a face (side by side) do not overlap."""
    a, b = box("A"), box("B")
    rep = check([a, b], [Placement.of(a, 0, 0, 0), Placement.of(b, 50, 0, 0)])
    assert rep.is_valid


def test_overlap_in_two_axes_only_is_not_overlap() -> None:
    """Footprints overlapping but separated in z (stacked) is not OVERLAP."""
    a, b = box("A"), box("B")
    rep = check([a, b], [Placement.of(a, 0, 0, 0), Placement.of(b, 0, 0, 50)])
    assert V.OVERLAP not in rep.codes()


def test_overlap_smaller_than_tol_is_ignored() -> None:
    """An intersection thinner than tol in one axis is not OVERLAP."""
    a, b = box("A"), box("B")
    rep = check([a, b], [Placement.of(a, 0, 0, 0), Placement.of(b, 50 - 1e-7, 0, 0)])
    assert V.OVERLAP not in rep.codes()


def test_boxes_in_different_vehicles_never_overlap() -> None:
    """Identical coordinates in two different vehicles are not OVERLAP."""
    a, b = box("A"), box("B")
    inst = make_instance([a, b])
    sol = make_solution(
        load([Placement.of(a, 0, 0, 0)], uid="V#1"), load([Placement.of(b, 0, 0, 0)], uid="V#2")
    )
    assert validate(inst, sol).is_valid


# --------------------------------------------------------------------------- H3 support


def _overhang(lower_len: float, **kw) -> ValidationReport:
    """A 100x100 top box resting on a lower box of length `lower_len` (width 100)."""
    lower = box("L", l=lower_len, w=100, h=50)
    top = box("T", l=100, w=100, h=20)
    return check([lower, top], [Placement.of(lower, 0, 0, 0), Placement.of(top, 0, 0, 50)], **kw)


def test_exactly_80_percent_support_passes() -> None:
    """A parcel with exactly 80% of its base supported is valid (default ratio 0.8)."""
    rep = _overhang(80)
    assert rep.is_valid
    assert rep.support_ratio["T"] == pytest.approx(0.8)


def test_79_percent_support_fails() -> None:
    """A parcel with 79% of its base supported is INSUFFICIENT_SUPPORT."""
    rep = _overhang(79)
    assert V.INSUFFICIENT_SUPPORT in rep.codes()
    assert rep.support_ratio["T"] == pytest.approx(0.79)


def test_support_ratio_parameter_lowered() -> None:
    """With support_ratio=0.75, 79% support is enough."""
    assert _overhang(79, support_ratio=0.75).is_valid


def test_support_ratio_parameter_raised() -> None:
    """With support_ratio=0.9, 80% support is not enough."""
    assert V.INSUFFICIENT_SUPPORT in _overhang(80, support_ratio=0.9).codes()


def test_floating_parcel_has_no_support() -> None:
    """A parcel in the air (nothing directly below) is INSUFFICIENT_SUPPORT."""
    a = box("A")
    rep = check([a], [Placement.of(a, 0, 0, 10)])
    assert V.INSUFFICIENT_SUPPORT in rep.codes()
    assert rep.support_ratio["A"] == pytest.approx(0.0)


def test_support_requires_top_face_at_same_height() -> None:
    """A lower box whose top face is below the parcel's base gives no support."""
    lower = box("L", l=100, w=100, h=49)
    top = box("T", l=100, w=100, h=20)
    rep = check([lower, top], [Placement.of(lower, 0, 0, 0), Placement.of(top, 0, 0, 50)])
    assert V.INSUFFICIENT_SUPPORT in rep.codes()


def test_support_is_summed_over_several_boxes() -> None:
    """Support from two boxes below adds up (40% + 40% = 80% passes)."""
    l1 = box("L1", l=40, w=100, h=50)
    l2 = box("L2", l=40, w=100, h=50)
    top = box("T", l=100, w=100, h=20)
    rep = check(
        [l1, l2, top],
        [Placement.of(l1, 0, 0, 0), Placement.of(l2, 60, 0, 0), Placement.of(top, 0, 0, 50)],
    )
    assert rep.is_valid
    assert rep.support_ratio["T"] == pytest.approx(0.8)


# --------------------------------------------------------------------------- H4 payload


def test_payload_exceeded() -> None:
    """Total weight above max_payload is PAYLOAD_EXCEEDED."""
    a, b = box("A", weight=500), box("B", weight=501)
    rep = check([a, b], [Placement.of(a, 0, 0, 0), Placement.of(b, 50, 0, 0)])
    assert V.PAYLOAD_EXCEEDED in rep.codes()


def test_payload_exactly_reached() -> None:
    """Total weight equal to max_payload is fine."""
    a, b = box("A", weight=500), box("B", weight=500)
    assert check([a, b], [Placement.of(a, 0, 0, 0), Placement.of(b, 50, 0, 0)]).is_valid


# --------------------------------------------------------------------------- H5 load on top


def _stack(lower_max: float, top_weight: float) -> ValidationReport:
    a = box("A", max_load_on_top=lower_max)
    b = box("B", weight=top_weight)
    return check([a, b], [Placement.of(a, 0, 0, 0), Placement.of(b, 0, 0, 50)])


def test_load_on_top_exactly_at_limit_passes() -> None:
    """Load on top equal to max_load_on_top is valid."""
    rep = _stack(10, 10)
    assert rep.is_valid
    assert rep.load_on_top["A"] == pytest.approx(10)
    assert rep.load_on_top["B"] == pytest.approx(0)


def test_load_on_top_exceeded() -> None:
    """Load on top above max_load_on_top is LOAD_ON_TOP_EXCEEDED."""
    rep = _stack(10, 10.5)
    assert V.LOAD_ON_TOP_EXCEEDED in rep.codes()
    v = next(v for v in rep.violations if v.code is V.LOAD_ON_TOP_EXCEEDED)
    assert "A" in v.cargo_ids


def test_load_on_top_is_transmitted_through_stack() -> None:
    """A box at the bottom of a 3-stack carries the weight of both boxes above it."""
    a = box("A", h=30, max_load_on_top=14)
    b = box("B", h=30, weight=10)
    c = box("C", h=30, weight=5)
    rep = check(
        [a, b, c], [Placement.of(a, 0, 0, 0), Placement.of(b, 0, 0, 30), Placement.of(c, 0, 0, 60)]
    )
    assert rep.load_on_top["A"] == pytest.approx(15)
    assert rep.load_on_top["B"] == pytest.approx(5)
    assert rep.load_on_top["C"] == pytest.approx(0)
    assert V.LOAD_ON_TOP_EXCEEDED in rep.codes()


def test_load_on_top_transitive_at_limit_passes() -> None:
    """The same 3-stack is valid when the bottom box may carry exactly 15 kg."""
    a = box("A", h=30, max_load_on_top=15)
    b = box("B", h=30, weight=10)
    c = box("C", h=30, weight=5)
    rep = check(
        [a, b, c], [Placement.of(a, 0, 0, 0), Placement.of(b, 0, 0, 30), Placement.of(c, 0, 0, 60)]
    )
    assert rep.is_valid


def test_load_split_in_proportion_to_contact_area() -> None:
    """A box resting on two boxes splits its weight by contact area (75% / 25%)."""
    a = box("A", l=75, w=100, h=50)
    b = box("B", l=25, w=100, h=50)
    t = box("T", l=100, w=100, h=20, weight=40)
    rep = check(
        [a, b, t], [Placement.of(a, 0, 0, 0), Placement.of(b, 75, 0, 0), Placement.of(t, 0, 0, 50)]
    )
    assert rep.load_on_top["A"] == pytest.approx(30)
    assert rep.load_on_top["B"] == pytest.approx(10)
    assert rep.is_valid


def test_split_load_checked_per_box() -> None:
    """The smaller share (10 kg) exceeding a 9 kg limit fails only for that box."""
    a = box("A", l=75, w=100, h=50, max_load_on_top=30)
    b = box("B", l=25, w=100, h=50, max_load_on_top=9)
    t = box("T", l=100, w=100, h=20, weight=40)
    rep = check(
        [a, b, t], [Placement.of(a, 0, 0, 0), Placement.of(b, 75, 0, 0), Placement.of(t, 0, 0, 50)]
    )
    bad = [v for v in rep.violations if v.code is V.LOAD_ON_TOP_EXCEEDED]
    assert len(bad) == 1
    assert "B" in bad[0].cargo_ids and "A" not in bad[0].cargo_ids


def test_split_then_stack_combines() -> None:
    """Weight from above a split box is passed on together with the box's own weight."""
    a = box("A", l=75, w=100, h=30)
    b = box("B", l=25, w=100, h=30)
    t = box("T", l=100, w=100, h=30, weight=20)
    u = box("U", l=100, w=100, h=30, weight=20)
    rep = check(
        [a, b, t, u],
        [
            Placement.of(a, 0, 0, 0),
            Placement.of(b, 75, 0, 0),
            Placement.of(t, 0, 0, 30),
            Placement.of(u, 0, 0, 60),
        ],
    )
    assert rep.load_on_top["T"] == pytest.approx(20)
    assert rep.load_on_top["A"] == pytest.approx(30)
    assert rep.load_on_top["B"] == pytest.approx(10)


# --------------------------------------------------------------------------- H6 soft


def test_soft_parcel_with_something_on_top_fails() -> None:
    """Placing any parcel on a soft parcel is SOFT_LOADED_ON_TOP."""
    s = soft("S")
    b = box("B", weight=1)
    rep = check([s, b], [Placement.of(s, 0, 0, 0), Placement.of(b, 0, 0, 50)])
    assert V.SOFT_LOADED_ON_TOP in rep.codes()


def test_soft_parcel_with_partial_contact_on_top_fails() -> None:
    """Even a small contact area on a soft parcel's top face is SOFT_LOADED_ON_TOP."""
    s = soft("S", l=10, w=100, h=50)
    l1 = box("L", l=90, w=100, h=50)
    b = box("B", l=100, w=100, h=10, weight=1)
    rep = check(
        [s, l1, b],
        [Placement.of(s, 0, 0, 0), Placement.of(l1, 10, 0, 0), Placement.of(b, 0, 0, 50)],
    )
    assert V.SOFT_LOADED_ON_TOP in rep.codes()


def test_soft_parcel_beside_box_is_valid() -> None:
    """A box next to a soft parcel (side contact only) is fine."""
    s = soft("S")
    b = box("B")
    rep = check([s, b], [Placement.of(s, 0, 0, 0), Placement.of(b, 50, 0, 0)])
    assert rep.is_valid


def test_soft_parcel_on_top_of_box_is_valid() -> None:
    """A soft parcel may itself rest on a box."""
    b = box("B")
    s = soft("S")
    rep = check([b, s], [Placement.of(b, 0, 0, 0), Placement.of(s, 0, 0, 50)])
    assert rep.is_valid
