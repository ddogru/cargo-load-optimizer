"""Small geometry helpers for axis-parallel boxes.

Every function takes a tolerance so that boxes that merely *touch* (shared face) are not
reported as overlapping because of floating-point noise.
"""

from __future__ import annotations

from .solution import Placement

TOL = 1e-6


def overlap_1d(a1: float, a2: float, b1: float, b2: float) -> float:
    """Length of the intersection of intervals [a1, a2) and [b1, b2); 0 if disjoint."""
    return max(0.0, min(a2, b2) - max(a1, b1))


def overlap_xy(a: Placement, b: Placement) -> float:
    """Area shared by the footprints of `a` and `b` in the floor (x–y) plane."""
    return overlap_1d(a.x, a.x2, b.x, b.x2) * overlap_1d(a.y, a.y2, b.y, b.y2)


def overlap_yz(a: Placement, b: Placement) -> float:
    """Area shared by the projections of `a` and `b` on the door plane (y–z)."""
    return overlap_1d(a.y, a.y2, b.y, b.y2) * overlap_1d(a.z, a.z2, b.z, b.z2)


def boxes_intersect(a: Placement, b: Placement, tol: float = TOL) -> bool:
    """True if the boxes share volume (more than `tol` in every axis)."""
    return (
        overlap_1d(a.x, a.x2, b.x, b.x2) > tol
        and overlap_1d(a.y, a.y2, b.y, b.y2) > tol
        and overlap_1d(a.z, a.z2, b.z, b.z2) > tol
    )


def rests_on(upper: Placement, lower: Placement, tol: float = TOL) -> float:
    """Contact area if `upper` stands directly on the top face of `lower`, else 0."""
    if abs(lower.z2 - upper.z) > tol:
        return 0.0
    area = overlap_xy(upper, lower)
    return area if area > tol else 0.0
