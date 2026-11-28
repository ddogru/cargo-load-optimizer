"""Bischoff & Ratcliff (OR-Library thpack) loader: parsing, mapping and packing."""

from __future__ import annotations

from pathlib import Path

import pytest

from cargo_loading.benchmarks import (
    BRBoxType,
    benchmark_instances,
    load_thpack,
    parse_thpack,
    to_instance,
)
from cargo_loading.models import CargoKind
from cargo_loading.packing import pack_extreme_points
from cargo_loading.schemas import InstanceSchema
from cargo_loading.solution import LoadedVehicle, Solution
from cargo_loading.validator import validate

FIXTURE = Path(__file__).parent / "data" / "thpack_tiny.txt"
RAW = Path(__file__).resolve().parents[1] / "data" / "benchmarks" / "raw"
THPACK1 = RAW / "thpack1.txt"
needs_real = pytest.mark.skipif(not THPACK1.exists(), reason="thpack1.txt not downloaded")


def test_parse_fixture_values() -> None:
    """Header, container and box-type lines are read exactly."""
    problems = load_thpack(FIXTURE)
    assert len(problems) == 2
    p1, p2 = problems
    assert (p1.number, p1.seed, p1.container) == (1, 1234567, (100, 50, 40))
    assert p1.box_types[0] == BRBoxType(1, (30, 20, 10), (False, True, True), 4)
    assert p1.box_types[2] == BRBoxType(3, (18, 16, 14), (True, False, False), 3)
    assert (p2.number, p2.seed, p2.container, len(p2.box_types)) == (2, 7654321, (60, 60, 60), 2)
    assert p1.num_boxes == 9 and p2.num_boxes == 6


def test_parse_without_seed_and_errors() -> None:
    """A header without seed (thpack8/9 style) gives seed None; malformed text raises."""
    (p,) = parse_thpack("1\n5\n10 10 10\n1\n1 2 1 3 1 4 1 2\n")
    assert p.seed is None and p.number == 5
    with pytest.raises(ValueError):
        parse_thpack("1\n5 1\n10 10 10\n2\n1 2 1 3 1 4 1 2\n")  # missing box line
    with pytest.raises(ValueError):
        parse_thpack("1\n5 1\n10 10 10\n1\n1 2 1 3 1 4 2 2\n")  # flag not 0/1


def test_counts_expand_to_cargos() -> None:
    """Every box becomes one cargo with a unique T{type}-{k} id."""
    inst = to_instance(load_thpack(FIXTURE)[0])
    assert len(inst.cargos) == 9
    ids = [c.id for c in inst.cargos]
    assert len(set(ids)) == 9
    assert ids[:4] == ["T1-1", "T1-2", "T1-3", "T1-4"]
    assert inst.name == "BR-1"  # fixture file name has no set digit
    assert all(
        c.stop == 1 and c.weight == 0 and c.kind is CargoKind.BOX and not c.fragile
        for c in inst.cargos
    )
    (v,) = inst.vehicles
    assert (v.length, v.width, v.height, v.cost) == (100, 50, 40, 1.0)


def test_orientation_mapping() -> None:
    """Height = listed height if allowed vertical, else first dimension allowed vertical."""
    t1, t2, t3 = load_thpack(FIXTURE)[0].box_types
    assert t1.mapped_dims() == (30, 20, 10)  # height flag 1 -> keep as listed
    assert t2.mapped_dims() == (15, 12, 25)  # height flag 0 -> length is first vertical
    assert t3.mapped_dims() == (16, 14, 18)  # only length may be vertical
    with pytest.raises(ValueError):
        BRBoxType(9, (1, 2, 3), (False, False, False), 1).mapped_dims()
    assert all(c.can_rotate for c in to_instance(load_thpack(FIXTURE)[0]).cargos)


def test_instance_schema_round_trip() -> None:
    """to_instance output passes the pydantic schema and converts back unchanged."""
    for inst in benchmark_instances([FIXTURE], limit=None):
        assert InstanceSchema.from_model(inst).to_model() == inst


def test_benchmark_instances_limit() -> None:
    """The limit takes the first problems of every file."""
    assert [i.name for i in benchmark_instances([FIXTURE, FIXTURE], limit=1)] == ["BR-1"] * 2


@needs_real
def test_real_thpack1_parses_and_boxes_fit() -> None:
    """thpack1 has 100 problems and every box fits the container in an allowed orientation."""
    problems = load_thpack(THPACK1)
    assert len(problems) == 100
    assert [p.number for p in problems] == list(range(1, 101))
    for p in problems:
        L, W, H = p.container  # noqa: N806
        for bt in p.box_types:
            assert any(a <= L and b <= W and c <= H for a, b, c in bt.allowed_orientations())


@needs_real
def test_real_first_problem_packs_validly() -> None:
    """pack_extreme_points on BR1 problem 1 gives a plan the validator accepts."""
    inst = to_instance(load_thpack(THPACK1)[0])
    vehicle = inst.vehicles[0]
    res = pack_extreme_points(vehicle, inst.cargos)
    sol = Solution(
        inst.name,
        [LoadedVehicle("C#1", vehicle.id, res.placements)],
        [c.id for c in res.unplaced],
        algorithm="extreme_points",
    )
    report = validate(inst, sol, allow_unassigned=True)
    assert report.is_valid, report.summary()
    assert res.placements
