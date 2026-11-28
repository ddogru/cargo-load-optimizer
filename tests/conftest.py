"""Shared factories for small, hand-built instances used by the validator/KPI/objective tests.

Default vehicle: a 100 x 100 x 100 cm cube, payload 1000 kg, cost 1000 TL. Numbers are kept
round so every expected value in the tests can be checked by hand.
"""

from __future__ import annotations

from cargo_loading.models import Cargo, CargoKind, Instance, Vehicle
from cargo_loading.solution import LoadedVehicle, Placement, Solution

__all__ = ["box", "soft", "van", "make_instance", "load", "make_solution", "Placement"]


def box(
    cid: str,
    l: float = 50,  # noqa: E741
    w: float = 50,
    h: float = 50,
    weight: float = 10,
    stop: int = 1,
    **kw,
) -> Cargo:
    """A rigid box with sensible defaults."""
    return Cargo(cid, length=l, width=w, height=h, weight=weight, stop=stop, **kw)


def soft(cid: str, l: float = 50, w: float = 50, h: float = 50, weight: float = 5, stop: int = 1):  # noqa: E741
    """A soft parcel (bag/sack)."""
    return Cargo(cid, length=l, width=w, height=h, weight=weight, stop=stop, kind=CargoKind.SOFT)


def van(
    vid: str = "V",
    cost: float = 1000,
    available: int | None = None,
    l: float = 100,  # noqa: E741
    w: float = 100,
    h: float = 100,
    payload: float = 1000,
) -> Vehicle:
    """A vehicle type, by default a 100 cm cube with payload 1000 kg and cost 1000."""
    return Vehicle(vid, f"Van {vid}", l, w, h, max_payload=payload, cost=cost, available=available)


def make_instance(cargos: list[Cargo], vehicles: list[Vehicle] | None = None) -> Instance:
    """Instance with the given cargos; num_stops is the largest stop used."""
    num_stops = max((c.stop for c in cargos), default=1)
    return Instance("test", num_stops, list(cargos), vehicles or [van()])


def load(placements: list[Placement], uid: str = "V#1", vehicle_id: str = "V") -> LoadedVehicle:
    """One loaded vehicle."""
    return LoadedVehicle(uid, vehicle_id, list(placements))


def make_solution(*loads: LoadedVehicle, unassigned: list[str] | None = None) -> Solution:
    """Solution made of the given loaded vehicles."""
    return Solution("test", loads=list(loads), unassigned=list(unassigned or []), runtime_s=1.5)
