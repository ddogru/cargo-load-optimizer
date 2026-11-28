"""Single-vehicle placement heuristics.

* `pack_first_fit` – the **baseline**: parcels in the given order (e.g. random), candidate
  positions are the three outer corners of every placed box, the first feasible position
  in "deep, low, left" order is taken. It knows nothing about delivery stops.
* `pack_extreme_points` – the **main heuristic**: LIFO-aware loading order, Extreme Points
  with projection (Crainic, Perboli & Tadei, 2008) and a merit function that first avoids
  blocking (rehandling), then builds compact walls from the cab towards the door.

Both use the same `VehicleState`, so both produce plans that satisfy every hard
constraint; they differ only in *which* feasible position they choose.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from ..geometry import TOL
from ..models import Cargo, CargoKind, Vehicle
from ..solution import Placement
from .state import VehicleState


@dataclass
class PackResult:
    placements: list[Placement] = field(default_factory=list)
    unplaced: list[Cargo] = field(default_factory=list)
    state: VehicleState | None = None


def lifo_order(cargos: Sequence[Cargo]) -> list[Cargo]:
    """Loading order that makes LIFO easy.

    The last stop is loaded first (deepest, at the cab), the first stop last (at the
    door). Within a stop: rigid boxes before soft ones (soft parcels must end on top),
    robust before fragile (fragile ones should not carry others), then big bases first
    (classic "largest first" rule: big items are hardest to fit later).
    """
    return sorted(
        cargos,
        key=lambda c: (
            -c.stop,
            c.kind is CargoKind.SOFT,
            c.fragile,
            -(c.length * c.width),
            -c.height,
            c.id,  # deterministic tie-break
        ),
    )


# ------------------------------------------------------------------------- baseline


def pack_first_fit(
    vehicle: Vehicle, cargos: Sequence[Cargo], *, support_ratio: float = 0.8
) -> PackResult:
    """Baseline: first feasible corner point, scanning from the cab, bottom, left."""
    state = VehicleState(vehicle, len(cargos), support_ratio)
    points = [(0.0, 0.0, 0.0)]
    result = PackResult(state=state)

    def key(pts: np.ndarray, size: tuple[float, float, float]) -> np.ndarray:
        return pts[:, [0, 2, 1]]  # x, then z, then y

    for c in cargos:
        cand = state.best_candidate(c, np.array(points), key)
        if cand is None:
            result.unplaced.append(c)
            continue
        p = state.place(c, cand)
        result.placements.append(p)
        points.extend([(p.x2, p.y, p.z), (p.x, p.y2, p.z), (p.x, p.y, p.z2)])
    return result


# --------------------------------------------------------------- extreme points


def _project(state: VehicleState, point: tuple[float, float, float], axis: int) -> float:
    """Slide `point` in the negative `axis` direction until it hits a box or the wall.

    Only boxes whose cross-section (the other two axes) contains the point can stop it.
    Returns the new coordinate on `axis`.
    """
    n = state.n
    p = np.asarray(point)
    if n == 0:
        return 0.0
    lo, hi = state.lo[:n], state.hi[:n]
    others = [a for a in range(3) if a != axis]
    inside = np.ones(n, dtype=bool)
    for a in others:
        inside &= (lo[:, a] <= p[a] + TOL) & (p[a] < hi[:, a] - TOL)
    behind = hi[:, axis] <= p[axis] + TOL
    stops = hi[inside & behind, axis]
    return float(stops.max()) if len(stops) else 0.0


def _new_extreme_points(state: VehicleState, p: Placement) -> list[tuple[float, float, float]]:
    """Corner points of the new box plus their projections onto the boxes below/behind."""
    corners = {
        0: (p.x2, p.y, p.z),  # in front (towards the door)
        1: (p.x, p.y2, p.z),  # to the right
        2: (p.x, p.y, p.z2),  # on top
    }
    out = list(corners.values())
    for axis, pt in corners.items():
        for proj_axis in range(3):
            if proj_axis == axis:
                continue
            q = list(pt)
            q[proj_axis] = _project(state, pt, proj_axis)
            out.append(tuple(q))
    return out


def _blocking_counts(state: VehicleState, pts: np.ndarray, size, stop: int) -> np.ndarray:
    """For every candidate point: how many LIFO blocking relations the box would create.

    Counts both directions: placed later-stop boxes that would block the new box, and
    placed earlier-stop boxes that the new box would block (same rule as kpi._blocks,
    direct relations only – the transitive part is left to the final KPI).
    """
    n = state.n
    if n == 0:
        return np.zeros(len(pts))
    sz = np.asarray(size)
    lo, hi = pts, pts + sz
    plo, phi = state.lo[:n], state.hi[:n]
    ov = np.minimum(hi[:, None, :], phi[None, :, :]) - np.maximum(lo[:, None, :], plo[None, :, :])
    ov_xy = (ov[:, :, 0] > TOL) & (ov[:, :, 1] > TOL)
    ov_yz = (ov[:, :, 1] > TOL) & (ov[:, :, 2] > TOL)
    later = state.stop[:n] > stop  # these must stay in after the new box leaves
    earlier = state.stop[:n] < stop
    # placed box j blocks new box: j above it or in front of it
    j_above = plo[None, :, 2] >= hi[:, None, 2] - TOL
    j_front = plo[None, :, 0] >= hi[:, None, 0] - TOL
    blocked_by = ((j_above & ov_xy) | (j_front & ov_yz)) & later[None, :]
    # new box blocks placed box i: new box above it or in front of it
    n_above = lo[:, None, 2] >= phi[None, :, 2] - TOL
    n_front = lo[:, None, 0] >= phi[None, :, 0] - TOL
    blocks = ((n_above & ov_xy) | (n_front & ov_yz)) & earlier[None, :]
    return blocked_by.sum(axis=1) + blocks.sum(axis=1)


def pack_extreme_points(
    vehicle: Vehicle,
    cargos: Sequence[Cargo],
    *,
    support_ratio: float = 0.8,
    order: str | None = "lifo",
) -> PackResult:
    """LIFO-aware Extreme Points heuristic for one vehicle.

    order="lifo" sorts the parcels with `lifo_order`; order=None keeps the given order
    (used by the metaheuristics, which search over the order themselves).

    Merit (lexicographic, smaller is better):
      1. number of blocking relations created (avoid rehandling),
      2. x + length – fill the vehicle as a sequence of walls from the cab to the door,
         so each stop forms a slab and the door side stays free for earlier stops,
      3. z – prefer low positions (stability, lower centre of gravity),
      4. y – left to right, for determinism.
    """
    seq = lifo_order(cargos) if order == "lifo" else list(cargos)
    state = VehicleState(vehicle, len(seq), support_ratio)
    result = PackResult(state=state)
    points: dict[tuple[float, float, float], None] = {(0.0, 0.0, 0.0): None}

    for c in seq:

        def key(pts: np.ndarray, size, c: Cargo = c) -> np.ndarray:
            blocks = _blocking_counts(state, pts, size, c.stop)
            return np.column_stack([blocks, pts[:, 0] + size[0], pts[:, 2], pts[:, 1]])

        cand = state.best_candidate(c, np.array(list(points)), key)
        if cand is None:
            result.unplaced.append(c)
            continue
        p = state.place(c, cand)
        result.placements.append(p)
        points.pop((cand.x, cand.y, cand.z), None)
        for q in _new_extreme_points(state, p):
            points.setdefault(tuple(round(v, 6) for v in q), None)
    return result
