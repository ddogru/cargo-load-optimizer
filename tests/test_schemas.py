"""Tests for the pydantic boundary schemas and the solution JSON format."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest
from pydantic import ValidationError

from cargo_loading.generator import generate_instance
from cargo_loading.models import Instance
from cargo_loading.schemas import (
    InstanceSchema,
    SolutionSchema,
    export_json_schemas,
    load_instance,
)
from cargo_loading.solution import LoadedVehicle, Placement, Solution


def _raw_instance() -> dict:
    return generate_instance(n_cargos=5, n_stops=3, seed=1).to_dict()


def test_generated_instance_passes_schema_and_round_trips(tmp_path: Path) -> None:
    """A generator instance is valid input and survives file -> schema -> model."""
    inst = generate_instance(n_cargos=30, seed=5)
    path = tmp_path / "i.json"
    inst.to_json(path)
    assert asdict(load_instance(path)) == asdict(inst)


def test_old_files_without_available_field_still_load(tmp_path: Path) -> None:
    """Backward compatibility: JSON written before `available` existed is accepted."""
    raw = _raw_instance()
    for v in raw["vehicles"]:
        del v["available"]
    path = tmp_path / "old.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert all(v.available is None for v in load_instance(path).vehicles)
    assert all(v.available is None for v in Instance.from_json(path).vehicles)


@pytest.mark.parametrize(
    ("mutate", "fragment"),
    [
        (lambda r: r["cargos"][0].update(length=0), "greater than 0"),
        (lambda r: r["cargos"][0].update(weight=-1), "greater than or equal to 0"),
        (lambda r: r["cargos"][0].update(stop=99), "stop > num_stops"),
        (lambda r: r["cargos"][1].update(id=r["cargos"][0]["id"]), "duplicate cargo ids"),
        (lambda r: r["cargos"][0].update(kind="liquid"), "kind"),
        (lambda r: r["cargos"][0].update(lenght=10), "lenght"),
        (lambda r: r.update(vehicles=[]), "vehicles"),
    ],
)
def test_invalid_instances_are_rejected(mutate, fragment: str) -> None:
    """Bad input is rejected at the boundary with a message naming the problem."""
    raw = _raw_instance()
    mutate(raw)
    with pytest.raises(ValidationError) as err:
        InstanceSchema.model_validate(raw)
    assert fragment in str(err.value)


def test_solution_json_round_trip(tmp_path: Path) -> None:
    """Solution -> JSON -> Solution is lossless and passes the schema."""
    inst = generate_instance(n_cargos=2, seed=1)
    c1, c2 = inst.cargos
    sol = Solution(
        instance_name=inst.name,
        loads=[
            LoadedVehicle(
                "V1#1", "V1", [Placement.of(c1, 0, 0, 0), Placement.of(c2, 50, 0, 0, True)]
            )
        ],
        algorithm="manual",
        runtime_s=0.5,
        meta={"seed": 1},
    )
    path = tmp_path / "s.json"
    sol.to_json(path)
    loaded = Solution.from_json(path)
    assert loaded == sol
    assert SolutionSchema.from_model(sol).to_model() == sol


def test_json_schema_export(tmp_path: Path) -> None:
    """JSON Schema files are produced for instance and solution."""
    paths = export_json_schemas(tmp_path)
    names = sorted(p.name for p in paths)
    assert names == ["instance.schema.json", "solution.schema.json"]
    schema = json.loads((tmp_path / "instance.schema.json").read_text())
    assert "cargos" in schema["properties"]
