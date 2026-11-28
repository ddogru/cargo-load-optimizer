"""Result data model: where every parcel ended up.

A `Solution` is produced by every algorithm (baseline, heuristics, metaheuristics, exact)
and consumed by the validator, the KPI module, the visualisation and the API. Keeping one
format for all of them is what makes the algorithms directly comparable.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .models import Cargo


@dataclass
class Placement:
    """One parcel placed in a vehicle.

    `(x, y, z)` is the corner closest to the cab-left-floor corner; `length/width/height`
    are the dimensions *as placed* along x/y/z. They are stored explicitly (instead of
    being derived from `rotated`) so a plan is self-describing and the validator can
    check that the two agree.
    """

    cargo_id: str
    x: float
    y: float
    z: float
    length: float
    width: float
    height: float
    rotated: bool = False

    @classmethod
    def of(cls, cargo: Cargo, x: float, y: float, z: float, rotated: bool = False) -> Placement:
        """Build a placement whose dimensions follow from the cargo and its rotation."""
        length, width = (cargo.width, cargo.length) if rotated else (cargo.length, cargo.width)
        return cls(cargo.id, x, y, z, length, width, cargo.height, rotated)

    @property
    def x2(self) -> float:
        return self.x + self.length

    @property
    def y2(self) -> float:
        return self.y + self.width

    @property
    def z2(self) -> float:
        return self.z + self.height

    @property
    def base_area(self) -> float:
        return self.length * self.width

    @property
    def volume_cm3(self) -> float:
        return self.length * self.width * self.height


@dataclass
class LoadedVehicle:
    """One physical vehicle used in the plan.

    `uid` identifies this vehicle in the plan (e.g. "V2#1"); `vehicle_id` refers to the
    vehicle *type* in the instance. Two trucks of the same type have different uids.
    """

    uid: str
    vehicle_id: str
    placements: list[Placement] = field(default_factory=list)


@dataclass
class Solution:
    instance_name: str
    loads: list[LoadedVehicle] = field(default_factory=list)
    unassigned: list[str] = field(default_factory=list)
    algorithm: str = ""
    runtime_s: float = 0.0
    meta: dict[str, Any] = field(default_factory=dict)

    def placements(self) -> list[tuple[LoadedVehicle, Placement]]:
        return [(lv, p) for lv in self.loads for p in lv.placements]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Solution:
        loads = [
            LoadedVehicle(
                uid=lv["uid"],
                vehicle_id=lv["vehicle_id"],
                placements=[Placement(**p) for p in lv.get("placements", [])],
            )
            for lv in data.get("loads", [])
        ]
        return cls(
            instance_name=data["instance_name"],
            loads=loads,
            unassigned=list(data.get("unassigned", [])),
            algorithm=data.get("algorithm", ""),
            runtime_s=float(data.get("runtime_s", 0.0)),
            meta=dict(data.get("meta", {})),
        )

    def to_json(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
        )

    @classmethod
    def from_json(cls, path: str | Path) -> Solution:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
