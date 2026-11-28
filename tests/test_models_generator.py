"""Smoke tests for the original data model and synthetic generator.

They pin down the behaviour that later phases must keep (backward compatibility):
same seed -> same data, JSON round-trip is lossless, import paths stay stable.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from cargo_loading.generator import DEFAULT_FLEET, SIZE_CLASSES, generate_instance
from cargo_loading.models import Cargo, CargoKind, Instance, Vehicle


def test_public_import_paths_are_stable() -> None:
    import cargo_loading

    assert cargo_loading.Cargo is Cargo
    assert cargo_loading.generate_instance is generate_instance


def test_volume_is_in_cubic_metres() -> None:
    c = Cargo("C1", length=100, width=100, height=100, weight=10, stop=1)
    assert c.volume == pytest.approx(1.0)
    v = Vehicle("V", "Test", 300, 200, 100, max_payload=1000, cost=1)
    assert v.volume == pytest.approx(6.0)


def test_same_seed_gives_identical_instance() -> None:
    a = generate_instance(n_cargos=40, seed=7)
    b = generate_instance(n_cargos=40, seed=7)
    assert asdict(a) == asdict(b)


def test_different_seed_gives_different_instance() -> None:
    a = generate_instance(n_cargos=40, seed=1)
    b = generate_instance(n_cargos=40, seed=2)
    assert asdict(a) != asdict(b)


def test_generated_values_respect_size_classes_and_stops() -> None:
    n_stops = 4
    inst = generate_instance(n_cargos=200, n_stops=n_stops, seed=3)
    max_len = max(s[2][1] for s in SIZE_CLASSES)
    max_kg = max(s[5][1] for s in SIZE_CLASSES)
    assert len(inst.cargos) == 200
    for c in inst.cargos:
        assert 1 <= c.stop <= n_stops
        assert 0 < c.length <= max_len
        assert 0 < c.weight <= max_kg
        if c.kind is CargoKind.SOFT:
            assert c.max_load_on_top == 0.0
            assert not c.fragile  # soft and fragile are mutually exclusive by design


def test_size_class_probabilities_sum_to_one() -> None:
    assert sum(s[1] for s in SIZE_CLASSES) == pytest.approx(1.0)


def test_json_round_trip_is_lossless(tmp_path: Path) -> None:
    inst = generate_instance(n_cargos=25, soft_ratio=0.3, seed=11)
    path = tmp_path / "inst.json"
    inst.to_json(path)

    # kind must be stored as a plain string so the file is language-neutral
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert {c["kind"] for c in raw["cargos"]} <= {"box", "soft"}

    loaded = Instance.from_json(path)
    assert asdict(loaded) == asdict(inst)
    assert all(isinstance(c.kind, CargoKind) for c in loaded.cargos)


def test_default_fleet_is_ordered_by_size_and_cost() -> None:
    volumes = [v.volume for v in DEFAULT_FLEET]
    costs = [v.cost for v in DEFAULT_FLEET]
    assert volumes == sorted(volumes)
    assert costs == sorted(costs)
