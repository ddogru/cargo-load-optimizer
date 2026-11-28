"""Incremental feasibility state of one vehicle while it is being packed.

Every placement heuristic asks this class "can parcel c go at position p?" and then
"place it". It enforces the same hard constraints as the validator (bounds, overlap,
support ratio, nothing on soft parcels, payload, load on top) but incrementally and
vectorised with numpy, because a heuristic asks this question thousands of times.

It is intentionally *not* used by the validator: the validator is the slow, independent
reference, this is the fast working copy. Tests check that every plan built with this
state passes the validator.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass

import numpy as np

from ..geometry import TOL
from ..models import Cargo, CargoKind, Vehicle
from ..solution import Placement


@dataclass
class Candidate:
    """A feasible position for a parcel, with the contacts it would create."""

    x: float
    y: float
    z: float
    rotated: bool
    length: float
    width: float
    supporters: list[tuple[int, float]]  # (index of placed box, contact area)


class VehicleState:
    def __init__(self, vehicle: Vehicle, capacity: int, support_ratio: float = 0.8) -> None:
        self.vehicle = vehicle
        self.support_ratio = support_ratio
        self.dims = np.array([vehicle.length, vehicle.width, vehicle.height], dtype=float)
        self.n = 0
        cap = max(capacity, 1)
        self.lo = np.zeros((cap, 3))  # min corner of each placed box
        self.hi = np.zeros((cap, 3))  # max corner
        self.soft = np.zeros(cap, dtype=bool)
        self.stop = np.zeros(cap, dtype=int)
        self.max_top = np.zeros(cap)
        self.received = np.zeros(cap)  # kg currently resting on each box
        self.supporters: list[list[tuple[int, float]]] = []  # (index, fraction of weight)
        self.cargos: list[Cargo] = []
        self.placements: list[Placement] = []
        self.weight = 0.0

    # ----------------------------------------------------------------- queries

    def orientations(self, cargo: Cargo) -> list[tuple[bool, float, float]]:
        """(rotated, length, width) options; a square base or can_rotate=False gives one."""
        opts = [(False, cargo.length, cargo.width)]
        if cargo.can_rotate and abs(cargo.length - cargo.width) > TOL:
            opts.append((True, cargo.width, cargo.length))
        return opts

    def feasible_mask(
        self,
        points: np.ndarray,
        size: tuple[float, float, float],
        support_ratio: float | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Vectorised geometric check of one box size at many points.

        Returns (mask of feasible points, contact-area matrix E×n). Checks bounds, overlap,
        support ratio and "nothing on soft parcels"; payload and load on top are checked
        separately because they do not depend on the position (payload) or need a graph
        walk (load on top). `support_ratio` overrides the vehicle-wide value for this check
        (used for grouped soft parcels, which need a fully supported base).
        """
        sz = np.asarray(size, dtype=float)
        in_bounds = np.all(points + sz <= self.dims + TOL, axis=1) & np.all(points >= -TOL, axis=1)
        if self.n == 0:
            return in_bounds & (points[:, 2] <= TOL), np.zeros((len(points), 0))
        # Speed-up: the E×n matrices below are the expensive part, so build them only for
        # points that pass the cheap bounds test, then scatter the results back.
        sel = np.flatnonzero(in_bounds)
        mask = np.zeros(len(points), dtype=bool)
        area = np.zeros((len(points), self.n))
        if len(sel):
            mask[sel], area[sel] = self._geometry(points[sel], sz, support_ratio)
        return mask, area

    def _geometry(
        self, points: np.ndarray, sz: np.ndarray, support_ratio: float | None
    ) -> tuple[np.ndarray, np.ndarray]:
        """Overlap, support, soft and touch-below checks for in-bounds points."""
        ratio = self.support_ratio if support_ratio is None else support_ratio
        lo = points
        hi = points + sz
        mask = np.ones(len(points), dtype=bool)
        n = self.n

        plo, phi = self.lo[:n], self.hi[:n]
        # overlap length per axis, shape (E, n, 3)
        ov = np.minimum(hi[:, None, :], phi[None, :, :]) - np.maximum(
            lo[:, None, :], plo[None, :, :]
        )
        intersects = np.all(ov > TOL, axis=2).any(axis=1)
        mask &= ~intersects

        # contacts: placed boxes whose top face is exactly at the candidate's base height
        touching = np.abs(phi[None, :, 2] - lo[:, None, 2]) <= TOL
        area = np.clip(ov[:, :, 0], 0, None) * np.clip(ov[:, :, 1], 0, None)
        area = np.where(touching & (area > TOL), area, 0.0)

        on_floor = lo[:, 2] <= TOL
        base = sz[0] * sz[1]
        supported = area.sum(axis=1) >= ratio * base - TOL
        mask &= on_floor | supported
        on_soft = (area[:, self.soft[:n]] > 0).any(axis=1)
        mask &= ~on_soft

        # Forbid sliding a box *under* an already placed one so that its top face touches
        # that box's base: it would change the support (and load split) of a box that is
        # already placed. Rare and conservative; it keeps every placed box's supporters
        # fixed, which is what makes the incremental load bookkeeping exact.
        touch_below = np.abs(plo[None, :, 2] - hi[:, None, 2]) <= TOL
        xy = np.clip(ov[:, :, 0], 0, None) * np.clip(ov[:, :, 1], 0, None)
        mask &= ~(touch_below & (xy > TOL)).any(axis=1)
        return mask, area

    def load_ok(self, cargo: Cargo, supporters: list[tuple[int, float]]) -> bool:
        """Would adding `cargo` on these supporters overload any box below?

        Mirrors the validator's rule: weight is split among supporters in proportion to
        contact area and passed further down the same way. We only propagate the *extra*
        weight (the model is linear), walking from high boxes to low ones.
        """
        return self.load_ok_multi([(cargo.weight, supporters)])

    def load_ok_multi(self, items: list[tuple[float, list[tuple[int, float]]]]) -> bool:
        """`load_ok` for several new parcels at once: [(weight, supporters), ...]."""
        extra: dict[int, float] = {}
        heap: list[tuple[float, int]] = []
        for weight, supporters in items:
            total = sum(a for _, a in supporters)
            for j, a in supporters:
                if j not in extra:
                    heapq.heappush(heap, (-self.lo[j, 2], j))
                extra[j] = extra.get(j, 0.0) + weight * a / total
        while heap:
            _, j = heapq.heappop(heap)
            d = extra.pop(j)
            if self.received[j] + d > self.max_top[j] + TOL and not self.soft[j]:
                return False
            for k, frac in self.supporters[j]:
                if k not in extra:
                    heapq.heappush(heap, (-self.lo[k, 2], k))
                extra[k] = extra.get(k, 0.0) + d * frac
        return True

    def contacts(self, point: tuple[float, float, float], size) -> list[tuple[int, float]]:
        """Placed boxes a box of `size` at `point` would stand on, with contact areas."""
        _, area = self.feasible_mask(np.array([point], dtype=float), size, support_ratio=0.0)
        if area.shape[1] == 0:
            return []
        row = area[0]
        return [(int(j), float(row[j])) for j in np.flatnonzero(row > 0)]

    def payload_ok(self, cargo: Cargo) -> bool:
        return self.weight + cargo.weight <= self.vehicle.max_payload + TOL

    # ---------------------------------------------------------------- mutation

    def place(self, cargo: Cargo, cand: Candidate) -> Placement:
        i = self.n
        if i == len(self.lo):  # grow arrays (rare: capacity is normally the item count)
            for name in ("lo", "hi"):
                setattr(
                    self, name, np.vstack([getattr(self, name), np.zeros_like(getattr(self, name))])
                )
            for name in ("soft", "stop", "max_top", "received"):
                arr = getattr(self, name)
                setattr(self, name, np.concatenate([arr, np.zeros_like(arr)]))
        self.lo[i] = (cand.x, cand.y, cand.z)
        self.hi[i] = (cand.x + cand.length, cand.y + cand.width, cand.z + cargo.height)
        self.soft[i] = cargo.kind is CargoKind.SOFT
        self.stop[i] = cargo.stop
        self.max_top[i] = cargo.max_load_on_top

        total = sum(a for _, a in cand.supporters)
        fractions = [(j, a / total) for j, a in cand.supporters] if total > 0 else []
        self.supporters.append(fractions)
        # push the new weight down the support graph (same walk as load_ok, committed)
        pending = {j: cargo.weight * f for j, f in fractions}
        while pending:
            j = max(pending, key=lambda k: self.lo[k, 2])
            d = pending.pop(j)
            self.received[j] += d
            for k, f in self.supporters[j]:
                pending[k] = pending.get(k, 0.0) + d * f

        self.n += 1
        self.weight += cargo.weight
        self.cargos.append(cargo)
        p = Placement.of(cargo, cand.x, cand.y, cand.z, cand.rotated)
        self.placements.append(p)
        return p

    # ---------------------------------------------------------------- helpers

    def best_candidate(
        self,
        cargo: Cargo,
        points: np.ndarray,
        key_fn,
        *,
        support_ratio: float | None = None,
        load_check=None,
        orientations: list[tuple[bool, float, float]] | None = None,
    ) -> Candidate | None:
        """Feasible candidate with the lexicographically smallest key; None if none fits.

        `key_fn(points, size) -> array (m, k)` scores many points at once (vectorised).
        Candidates are sorted by key first and checked for load on top only in that order,
        so the expensive graph walk runs for as few positions as possible.
        `load_check(candidate) -> bool` replaces the default load-on-top check (used when
        one "cargo" is really a group of parcels whose weights must be pushed down
        individually). `orientations` restricts the orientations tried (default: all).
        """
        if not self.payload_ok(cargo) or len(points) == 0:
            return None
        rows = []  # (keys, point index, rotated, length, width, area matrix)
        for rotated, length, width in orientations or self.orientations(cargo):
            size = (length, width, cargo.height)
            mask, area = self.feasible_mask(points, size, support_ratio)
            idx = np.flatnonzero(mask)
            if len(idx):
                rows.append(
                    (
                        np.asarray(key_fn(points[idx], size), float),
                        idx,
                        rotated,
                        length,
                        width,
                        area,
                    )
                )
        if not rows:
            return None
        keys = np.vstack([r[0] for r in rows])
        owner = np.concatenate([np.full(len(r[1]), k) for k, r in enumerate(rows)])
        local = np.concatenate([np.arange(len(r[1])) for r in rows])
        order = np.lexsort(keys.T[::-1])  # first column is the most important
        for o in order:
            _, idx, rotated, length, width, area = rows[owner[o]]
            e = idx[local[o]]
            row = area[e] if area.shape[1] else np.zeros(0)
            sup = [(int(j), float(row[j])) for j in np.flatnonzero(row > 0)]
            x, y, z = (float(v) for v in points[e])
            cand = Candidate(x, y, z, rotated, length, width, sup)
            ok = load_check(cand) if load_check is not None else self.load_ok(cargo, sup)
            if ok:
                return cand
        return None
