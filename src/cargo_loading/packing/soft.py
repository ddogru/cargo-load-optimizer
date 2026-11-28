"""Soft-parcel (bag/sack) strategies.

Soft parcels can carry nothing on top, so where they go matters a lot: a bag in the
middle of the floor "kills" all the space above it. Three strategies are compared:

* **(A) individual** – a bag is just a box that cannot be loaded (the default; no special
  handling, the merit function decides).
* **(B) reserved zone** – rigid boxes may only use the lower part of the vehicle
  (height `H − h_zone`); the top layer of height `h_zone` is kept for bags, which are
  loaded afterwards on top of the box stacks.
* **(C) virtual enclosing box** – bags of the same stop are grouped side by side into a
  row; the row's bounding box is placed like one parcel (fully supported, nothing on
  top), then expanded back into the real bags. Fewer, larger items are easier to place,
  at the cost of the empty space inside the bounding box.

This module only builds the groups for (C); the packing itself is in `heuristics.py`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from ..models import Cargo, CargoKind

SOFT_STRATEGIES = ("individual", "zone", "virtual")

# Maximum width of one virtual row as a share of the vehicle width. Rows across the full
# width are hard to place, because the enclosing box needs a fully supported base. In a
# quick check (8 seeds, 150 parcels, 30 % soft, panel vans) a third of the width needed
# fewer vans than full or half width (30 vs 34 vans in total). Phase 7 measures it properly.
VIRTUAL_ROW_WIDTH_RATIO = 1 / 3


@dataclass
class Member:
    cargo: Cargo
    dx: float  # offset inside the group along x
    dy: float  # offset inside the group along y
    rotated: bool

    @property
    def length(self) -> float:
        return self.cargo.width if self.rotated else self.cargo.length

    @property
    def width(self) -> float:
        return self.cargo.length if self.rotated else self.cargo.width


@dataclass
class SoftGroup:
    """A row of bags of one stop, packed as a single virtual parcel."""

    cargo: Cargo  # the virtual enclosing box
    members: list[Member]


def build_virtual_groups(
    softs: Sequence[Cargo],
    vehicle_width: float,
    row_width_ratio: float = VIRTUAL_ROW_WIDTH_RATIO,
) -> list[SoftGroup]:
    """Group bags per stop into rows across the vehicle width (simple shelf rule).

    Bags are sorted by height (then length) so that bags of similar size share a row,
    which keeps the wasted space inside the bounding box small. Each bag is turned so its
    shorter side lies across the vehicle (more bags per row) when it may rotate.
    """
    max_width = vehicle_width * row_width_ratio
    by_stop: dict[int, list[Cargo]] = defaultdict(list)
    for c in softs:
        by_stop[c.stop].append(c)

    groups: list[SoftGroup] = []
    for stop in sorted(by_stop):
        bags = sorted(by_stop[stop], key=lambda c: (-c.height, -max(c.length, c.width), c.id))
        rows: list[list[Member]] = [[]]
        used = 0.0
        for bag in bags:
            m = Member(bag, 0.0, 0.0, rotated=bag.can_rotate and bag.width > bag.length)
            if used + m.width > max_width and rows[-1]:
                rows.append([])
                used = 0.0
            m.dy = used
            rows[-1].append(m)
            used += m.width
        for k, row in enumerate(r for r in rows if r):
            groups.append(_make_group(stop, k + 1, row))
    return groups


def _make_group(stop: int, k: int, row: list[Member]) -> SoftGroup:
    """The enclosing box of one row of bags (nothing may be put on it)."""
    virtual = Cargo(
        id=f"VSOFT-{stop}-{k}",
        length=max(m.length for m in row),
        width=sum(m.width for m in row),
        height=max(m.cargo.height for m in row),
        weight=sum(m.cargo.weight for m in row),
        stop=stop,
        fragile=False,
        max_load_on_top=0.0,
        can_rotate=False,  # rotating would also have to rotate every member
        kind=CargoKind.SOFT,
    )
    return SoftGroup(virtual, row)
