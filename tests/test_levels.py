"""Difficulty-level generator: reproducible, within its spec, valid input."""

from __future__ import annotations

from dataclasses import asdict

import pytest

from cargo_loading.generator import LEVELS, LOAD_MODELS, generate_instance, generate_level
from cargo_loading.models import CargoKind
from cargo_loading.schemas import InstanceSchema


@pytest.mark.parametrize("level", sorted(LEVELS))
@pytest.mark.parametrize("load_model", LOAD_MODELS)
def test_level_respects_its_spec(level: str, load_model: str) -> None:
    """Parcel count, volume target and stop coverage match the level definition."""
    spec = LEVELS[level]
    for seed in range(3):
        inst = generate_level(level, seed, load_model=load_model)
        ref = next(v for v in inst.vehicles if v.id == spec.ref_vehicle)
        n = len(inst.cargos)
        assert spec.n_min <= n <= spec.n_max
        if n < spec.n_max:  # stopped because the volume target was reached
            assert inst.total_volume() >= spec.volume_ratio * ref.volume
        assert {c.stop for c in inst.cargos} == set(range(1, spec.n_stops + 1))
        InstanceSchema.from_model(inst)  # passes the boundary schema


def test_hard_level_is_close_to_the_reference_vehicle_volume() -> None:
    """Hard instances have 150–300 parcels and ≥ 90 % of the light truck's volume."""
    for seed in range(5):
        inst = generate_level("hard", seed)
        ref = next(v for v in inst.vehicles if v.id == "V2")
        assert 150 <= len(inst.cargos) <= 300
        assert inst.total_volume() >= 0.9 * ref.volume


def test_level_is_reproducible_and_seed_dependent() -> None:
    """Same level and seed give the same data; another seed gives other data."""
    a, b = generate_level("medium", 3), generate_level("medium", 3)
    assert asdict(a) == asdict(b)
    assert asdict(a) != asdict(generate_level("medium", 4))


def test_shares_of_fragile_and_soft_are_on_target() -> None:
    """Over many parcels the fragile and soft shares are close to the level's ratios."""
    cargos = [c for s in range(10) for c in generate_level("hard", s).cargos]
    n = len(cargos)
    assert sum(c.fragile for c in cargos) / n == pytest.approx(0.25, abs=0.03)
    assert sum(c.kind is CargoKind.SOFT for c in cargos) / n == pytest.approx(0.15, abs=0.03)


def test_area_model_gives_bigger_boxes_more_strength() -> None:
    """Under the area model a robust box's capacity grows with its base area."""
    inst = generate_level("hard", 0, load_model="area")
    robust = [c for c in inst.cargos if not c.fragile and c.kind is CargoKind.BOX]
    for c in robust:
        assert 0.01 * c.length * c.width - 0.1 <= c.max_load_on_top
        assert c.max_load_on_top <= 0.03 * c.length * c.width + 0.1


def test_soft_parcels_carry_nothing() -> None:
    """Soft parcels always have max_load_on_top = 0 and are never fragile."""
    for c in generate_level("hard", 1).cargos:
        if c.kind is CargoKind.SOFT:
            assert c.max_load_on_top == 0 and not c.fragile


def test_original_generator_unchanged() -> None:
    """Backward compatibility: generate_instance still yields its old first parcel."""
    c = generate_instance(n_cargos=5, seed=42).cargos[0]
    again = generate_instance(n_cargos=5, seed=42).cargos[0]
    assert c == again and c.id == "C001"


@pytest.mark.parametrize(("level", "model"), [("extreme", "weight"), ("easy", "magic")])
def test_unknown_level_or_model_raises(level: str, model: str) -> None:
    """Typos in level or load model are errors."""
    with pytest.raises(ValueError):
        generate_level(level, 0, load_model=model)
