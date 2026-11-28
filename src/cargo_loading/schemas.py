"""Validated JSON schemas (pydantic) for the input instance and the output plan.

Why both dataclasses and pydantic models? The dataclasses in `models.py`/`solution.py`
are the lightweight objects the algorithms work with (fast, no validation overhead in
inner loops). The pydantic models here sit at the system boundary – files, the demo app
and the API – where bad input must be rejected with a clear message. Conversion is
one function call in each direction.

Run `python -m cargo_loading.schemas docs/schemas` to export JSON Schema files.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Cargo, CargoKind, Instance, Vehicle
from .solution import Solution


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # typos in field names become errors


class CargoSchema(_Strict):
    id: str = Field(min_length=1)
    length: float = Field(gt=0, description="cm")
    width: float = Field(gt=0, description="cm")
    height: float = Field(gt=0, description="cm")
    weight: float = Field(ge=0, description="kg")
    stop: int = Field(ge=1, description="delivery stop, 1 = first")
    fragile: bool = False
    max_load_on_top: float = Field(default=1e9, ge=0, description="kg")
    can_rotate: bool = True
    kind: CargoKind = CargoKind.BOX


class VehicleSchema(_Strict):
    id: str = Field(min_length=1)
    name: str
    length: float = Field(gt=0, description="inner length, cm")
    width: float = Field(gt=0, description="inner width, cm")
    height: float = Field(gt=0, description="inner height, cm")
    max_payload: float = Field(gt=0, description="kg")
    cost: float = Field(ge=0, description="trip cost, TL")
    available: int | None = Field(default=None, ge=0, description="null = unlimited")


class InstanceSchema(_Strict):
    name: str
    num_stops: int = Field(ge=1)
    cargos: list[CargoSchema]
    vehicles: list[VehicleSchema] = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> InstanceSchema:
        for kind, items in (("cargo", self.cargos), ("vehicle", self.vehicles)):
            ids = [x.id for x in items]
            dup = sorted({i for i in ids if ids.count(i) > 1})
            if dup:
                raise ValueError(f"duplicate {kind} ids: {dup}")
        bad = [c.id for c in self.cargos if c.stop > self.num_stops]
        if bad:
            raise ValueError(f"stop > num_stops ({self.num_stops}) for cargos {bad}")
        return self

    def to_model(self) -> Instance:
        return Instance.from_dict(self.model_dump())

    @classmethod
    def from_model(cls, instance: Instance) -> InstanceSchema:
        return cls.model_validate(instance.to_dict())


class PlacementSchema(_Strict):
    cargo_id: str
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    z: float = Field(ge=0)
    length: float = Field(gt=0)
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    rotated: bool = False


class LoadedVehicleSchema(_Strict):
    uid: str
    vehicle_id: str
    placements: list[PlacementSchema] = []


class SolutionSchema(_Strict):
    instance_name: str
    loads: list[LoadedVehicleSchema] = []
    unassigned: list[str] = []
    algorithm: str = ""
    runtime_s: float = Field(default=0.0, ge=0)
    meta: dict[str, Any] = {}

    def to_model(self) -> Solution:
        return Solution.from_dict(self.model_dump())

    @classmethod
    def from_model(cls, solution: Solution) -> SolutionSchema:
        return cls.model_validate(solution.to_dict())


def load_instance(path: str | Path) -> Instance:
    """Read and validate an instance JSON file (raises pydantic.ValidationError)."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return InstanceSchema.model_validate(raw).to_model()


def export_json_schemas(directory: str | Path) -> list[Path]:
    """Write instance.schema.json and solution.schema.json into `directory`."""
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, model in (("instance", InstanceSchema), ("solution", SolutionSchema)):
        path = out / f"{name}.schema.json"
        path.write_text(json.dumps(model.model_json_schema(), indent=2) + "\n", encoding="utf-8")
        written.append(path)
    return written


# Re-exported so callers can type-annotate without importing models separately.
__all__ = [
    "Cargo",
    "CargoSchema",
    "Instance",
    "InstanceSchema",
    "LoadedVehicleSchema",
    "PlacementSchema",
    "SolutionSchema",
    "Vehicle",
    "VehicleSchema",
    "export_json_schemas",
    "load_instance",
]


if __name__ == "__main__":
    for p in export_json_schemas(sys.argv[1] if len(sys.argv) > 1 else "docs/schemas"):
        print(p)
