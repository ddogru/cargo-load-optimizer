"""Independent checker for the hard constraints of a loading plan.

The validator is deliberately separate from every algorithm and written for clarity, not
speed (pairwise O(n²) checks per vehicle). All algorithms are tested *through* it: an
algorithm is only considered correct if the validator finds no violation in its output.
The rules implemented here are exactly those of docs/PROBLEM_DEFINITION.md §5.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum

from .geometry import TOL, boxes_intersect, rests_on
from .models import Cargo, CargoKind, Instance, Vehicle
from .solution import LoadedVehicle, Placement, Solution


class ViolationCode(StrEnum):
    UNKNOWN_CARGO = "unknown_cargo"
    DUPLICATE_CARGO = "duplicate_cargo"
    UNASSIGNED_CARGO = "unassigned_cargo"
    UNKNOWN_VEHICLE = "unknown_vehicle"
    DUPLICATE_VEHICLE_UID = "duplicate_vehicle_uid"
    FLEET_LIMIT = "fleet_limit"
    DIMENSION_MISMATCH = "dimension_mismatch"
    ROTATION_NOT_ALLOWED = "rotation_not_allowed"
    OUT_OF_BOUNDS = "out_of_bounds"
    OVERLAP = "overlap"
    INSUFFICIENT_SUPPORT = "insufficient_support"
    PAYLOAD_EXCEEDED = "payload_exceeded"
    LOAD_ON_TOP_EXCEEDED = "load_on_top_exceeded"
    SOFT_LOADED_ON_TOP = "soft_loaded_on_top"


@dataclass
class Violation:
    code: ViolationCode
    message: str
    vehicle_uid: str | None = None
    cargo_ids: tuple[str, ...] = ()


@dataclass
class ValidationReport:
    violations: list[Violation] = field(default_factory=list)
    # Diagnostics, useful for tests and for showing *how close* a plan is to a limit.
    load_on_top: dict[str, float] = field(default_factory=dict)  # kg resting on each parcel
    support_ratio: dict[str, float] = field(default_factory=dict)  # supported share of base

    @property
    def is_valid(self) -> bool:
        return not self.violations

    def codes(self) -> set[ViolationCode]:
        return {v.code for v in self.violations}

    def count(self, code: ViolationCode) -> int:
        return sum(1 for v in self.violations if v.code == code)

    def summary(self) -> str:
        if self.is_valid:
            return "valid"
        counts = Counter(v.code.value for v in self.violations)
        return ", ".join(f"{code}: {n}" for code, n in sorted(counts.items()))


def validate(
    instance: Instance,
    solution: Solution,
    *,
    support_ratio: float = 0.8,
    tol: float = TOL,
    allow_unassigned: bool = False,
) -> ValidationReport:
    """Check `solution` against every hard constraint and list all violations found.

    `allow_unassigned=True` accepts plans that leave parcels behind (used for benchmark
    variants where only part of the parcels can fit); missing parcels are always errors.
    """
    report = ValidationReport()
    cargos = instance.cargo_by_id()
    vehicles = instance.vehicle_by_id()
    _check_bookkeeping(instance, solution, cargos, vehicles, allow_unassigned, report)

    for load in solution.loads:
        vehicle = vehicles.get(load.vehicle_id)
        if vehicle is None:
            continue  # already reported; without dimensions nothing else can be checked
        placed = [(p, cargos[p.cargo_id]) for p in load.placements if p.cargo_id in cargos]
        _check_vehicle(load, vehicle, placed, support_ratio, tol, report)
    return report


# --------------------------------------------------------------------------- bookkeeping


def _check_bookkeeping(
    instance: Instance,
    solution: Solution,
    cargos: dict[str, Cargo],
    vehicles: dict[str, Vehicle],
    allow_unassigned: bool,
    report: ValidationReport,
) -> None:
    add = report.violations.append

    uid_counts = Counter(lv.uid for lv in solution.loads)
    for uid, n in uid_counts.items():
        if n > 1:
            add(
                Violation(
                    ViolationCode.DUPLICATE_VEHICLE_UID, f"vehicle uid {uid!r} used {n}x", uid
                )
            )

    type_counts = Counter(lv.vehicle_id for lv in solution.loads)
    for vid, n in type_counts.items():
        vehicle = vehicles.get(vid)
        if vehicle is None:
            add(Violation(ViolationCode.UNKNOWN_VEHICLE, f"vehicle type {vid!r} not in instance"))
        elif vehicle.available is not None and n > vehicle.available:
            add(
                Violation(
                    ViolationCode.FLEET_LIMIT,
                    f"{n} vehicles of type {vid!r} used, only {vehicle.available} available",
                )
            )

    seen: Counter[str] = Counter()
    for lv, p in solution.placements():
        if p.cargo_id not in cargos:
            add(
                Violation(
                    ViolationCode.UNKNOWN_CARGO, "cargo not in instance", lv.uid, (p.cargo_id,)
                )
            )
            continue
        seen[p.cargo_id] += 1
    for cid in solution.unassigned:
        if cid not in cargos:
            add(
                Violation(
                    ViolationCode.UNKNOWN_CARGO, "unassigned cargo not in instance", None, (cid,)
                )
            )
            continue
        seen[cid] += 1
        if not allow_unassigned:
            add(Violation(ViolationCode.UNASSIGNED_CARGO, "cargo left unassigned", None, (cid,)))

    for cid, n in seen.items():
        if n > 1:
            add(Violation(ViolationCode.DUPLICATE_CARGO, f"cargo appears {n} times", None, (cid,)))
    for c in instance.cargos:
        if c.id not in seen:
            add(
                Violation(
                    ViolationCode.UNASSIGNED_CARGO, "cargo missing from solution", None, (c.id,)
                )
            )


# ------------------------------------------------------------------------ per vehicle


def _check_vehicle(
    load: LoadedVehicle,
    vehicle: Vehicle,
    placed: list[tuple[Placement, Cargo]],
    support_ratio: float,
    tol: float,
    report: ValidationReport,
) -> None:
    add = report.violations.append
    uid = load.uid

    # H0 dimensions and H7 rotation
    for p, c in placed:
        if p.rotated and not c.can_rotate:
            add(Violation(ViolationCode.ROTATION_NOT_ALLOWED, "cargo may not rotate", uid, (c.id,)))
        expected = Placement.of(c, p.x, p.y, p.z, p.rotated)
        dims_ok = all(
            abs(a - b) <= tol
            for a, b in (
                (p.length, expected.length),
                (p.width, expected.width),
                (p.height, expected.height),
            )
        )
        if not dims_ok:
            add(
                Violation(
                    ViolationCode.DIMENSION_MISMATCH,
                    f"placed {p.length}x{p.width}x{p.height}, expected "
                    f"{expected.length}x{expected.width}x{expected.height}",
                    uid,
                    (c.id,),
                )
            )

    # H1 bounds
    for p, c in placed:
        inside = (
            p.x >= -tol
            and p.y >= -tol
            and p.z >= -tol
            and p.x2 <= vehicle.length + tol
            and p.y2 <= vehicle.width + tol
            and p.z2 <= vehicle.height + tol
        )
        if not inside:
            add(Violation(ViolationCode.OUT_OF_BOUNDS, "cargo outside vehicle", uid, (c.id,)))

    # H2 overlap (pairwise)
    for i in range(len(placed)):
        for j in range(i + 1, len(placed)):
            if boxes_intersect(placed[i][0], placed[j][0], tol):
                ids = (placed[i][1].id, placed[j][1].id)
                add(Violation(ViolationCode.OVERLAP, "cargos intersect", uid, ids))

    # H4 payload
    total = sum(c.weight for _, c in placed)
    if total > vehicle.max_payload + tol:
        add(
            Violation(
                ViolationCode.PAYLOAD_EXCEEDED,
                f"load {total:.1f} kg > payload {vehicle.max_payload:.1f} kg",
                uid,
            )
        )

    # Contacts: for every parcel, the parcels it stands on and the contact areas.
    supporters: dict[int, list[tuple[int, float]]] = {}
    for i, (pi, _) in enumerate(placed):
        if pi.z <= tol:
            continue
        supporters[i] = [
            (j, area)
            for j, (pj, _) in enumerate(placed)
            if j != i and (area := rests_on(pi, pj, tol)) > 0
        ]

    # H3 support and H6 nothing on soft parcels
    for i, (pi, ci) in enumerate(placed):
        if pi.z <= tol:
            report.support_ratio[ci.id] = 1.0
            continue
        supported = sum(a for _, a in supporters[i])
        ratio = supported / pi.base_area if pi.base_area > 0 else 0.0
        report.support_ratio[ci.id] = ratio
        if ratio < support_ratio - tol:
            add(
                Violation(
                    ViolationCode.INSUFFICIENT_SUPPORT,
                    f"only {ratio:.1%} of base supported (min {support_ratio:.0%})",
                    uid,
                    (ci.id,),
                )
            )
        for j, _ in supporters[i]:
            cj = placed[j][1]
            if cj.kind is CargoKind.SOFT:
                add(
                    Violation(
                        ViolationCode.SOFT_LOADED_ON_TOP,
                        "cargo rests on a soft cargo",
                        uid,
                        (cj.id, ci.id),
                    )
                )

    # H5 load on top: push weight down from the highest parcel to the lowest, splitting
    # it among supporters in proportion to the contact area (PROBLEM_DEFINITION §5.1).
    received = [0.0] * len(placed)
    for i in sorted(range(len(placed)), key=lambda k: placed[k][0].z, reverse=True):
        sup = supporters.get(i, [])
        contact = sum(a for _, a in sup)
        if contact <= 0:
            continue  # on the floor (or floating, which H3 already reports)
        carried = placed[i][1].weight + received[i]
        for j, area in sup:
            received[j] += carried * area / contact

    for k, (_, c) in enumerate(placed):
        report.load_on_top[c.id] = received[k]
        # Soft parcels are covered by H6 (nothing on top at all); avoid a duplicate report.
        if c.kind is not CargoKind.SOFT and received[k] > c.max_load_on_top + tol:
            add(
                Violation(
                    ViolationCode.LOAD_ON_TOP_EXCEEDED,
                    f"{received[k]:.1f} kg on top > allowed {c.max_load_on_top:.1f} kg",
                    uid,
                    (c.id,),
                )
            )
