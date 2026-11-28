"""Soft-parcel strategies: (A) individual, (B) reserved zone, (C) virtual enclosing box."""

from __future__ import annotations

import pytest

from cargo_loading.generator import DEFAULT_FLEET, generate_instance
from cargo_loading.models import Cargo, CargoKind, Instance, Vehicle
from cargo_loading.packing import pack_extreme_points
from cargo_loading.packing.soft import SOFT_STRATEGIES, build_virtual_groups
from cargo_loading.solution import LoadedVehicle, Solution
from cargo_loading.solver import pack_into_vehicles
from cargo_loading.validator import validate

VAN = DEFAULT_FLEET[0]


def bag(i: str, stop: int, l_: float = 40, w: float = 30, h: float = 20) -> Cargo:
    return Cargo(i, l_, w, h, 2, stop=stop, kind=CargoKind.SOFT, max_load_on_top=0)


@pytest.mark.parametrize("strategy", SOFT_STRATEGIES)
@pytest.mark.parametrize("seed", range(4))
def test_every_strategy_gives_valid_complete_plans(strategy: str, seed: int) -> None:
    """With many bags (30 %), each strategy loads everything and passes the validator."""
    inst = generate_instance(n_cargos=100, n_stops=4, soft_ratio=0.3, seed=seed)
    loads, unassigned = pack_into_vehicles(
        inst, VAN, inst.cargos, lambda v, cs: pack_extreme_points(v, cs, soft_strategy=strategy)
    )
    sol = Solution(inst.name, loads, unassigned)
    report = validate(inst, sol)
    assert report.is_valid, report.summary()
    assert unassigned == []


def test_virtual_groups_split_by_stop_and_respect_row_width() -> None:
    """Groups never mix stops, and a row is at most the allowed share of the width."""
    bags = [bag(f"S{i}", stop=1 + i % 2) for i in range(10)]
    groups = build_virtual_groups(bags, vehicle_width=170, row_width_ratio=0.5)
    for g in groups:
        assert {m.cargo.stop for m in g.members} == {g.cargo.stop}
        assert g.cargo.width <= 85 + 1e-9
        assert g.cargo.kind is CargoKind.SOFT and g.cargo.max_load_on_top == 0
    assert sorted(m.cargo.id for g in groups for m in g.members) == sorted(b.id for b in bags)


def test_virtual_group_weight_and_size_enclose_members() -> None:
    """The enclosing box weighs as much as its bags and contains each of them."""
    bags = [bag("a", 1, 40, 30, 20), bag("b", 1, 50, 20, 25)]
    (g,) = build_virtual_groups(bags, vehicle_width=200, row_width_ratio=1.0)
    assert g.cargo.weight == pytest.approx(4)
    assert g.cargo.height == 25
    for m in g.members:
        assert m.dx + m.length <= g.cargo.length + 1e-9
        assert m.dy + m.width <= g.cargo.width + 1e-9


def test_virtual_strategy_places_real_bags_not_the_group() -> None:
    """The plan contains the real bag ids; virtual ids never leak into the solution."""
    cargos = [bag(f"S{i}", 1) for i in range(4)] + [Cargo("B", 60, 60, 60, 10, stop=2)]
    res = pack_extreme_points(VAN, cargos, soft_strategy="virtual")
    ids = {p.cargo_id for p in res.placements}
    assert ids == {c.id for c in cargos}
    assert not any(i.startswith("VSOFT") for i in ids)


def test_zone_keeps_rigid_boxes_below_reserved_layer() -> None:
    """In zone mode, rigid boxes end below H - h_zone when they fit there."""
    v = Vehicle("T", "test", 200, 100, 100, 1000, 1)
    cargos = [Cargo(f"B{i}", 50, 50, 30, 5, stop=1) for i in range(6)] + [bag("S", 1, h=40)]
    res = pack_extreme_points(v, cargos, soft_strategy="zone")
    rigid = [p for p in res.placements if p.cargo_id.startswith("B")]
    assert rigid and all(p.z2 <= 100 - 40 + 1e-9 for p in rigid)
    inst = Instance("z", 1, cargos, [v])
    assert validate(inst, Solution("z", [LoadedVehicle("T#1", "T", res.placements)])).is_valid


def test_unknown_strategy_raises() -> None:
    """A misspelt strategy name is an error."""
    with pytest.raises(ValueError):
        pack_extreme_points(VAN, [bag("S", 1)], soft_strategy="magic")
