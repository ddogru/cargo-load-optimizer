"""Loader for the Bischoff & Ratcliff (1995) container-loading test problems (BR1-BR7).

Source: OR-Library, files ``thpack1.txt`` ... ``thpack7.txt`` (100 problems each),
described at http://people.brunel.ac.uk/~mastjjb/jeb/orlib/thpackinfo.html and generated
for E.E. Bischoff and M.S.W. Ratcliff, "Issues in the development of approaches to
container loading", OMEGA 23(4) (1995) 377-390. Download them with
``python scripts/download_benchmarks.py`` (see data/benchmarks/README.md).

File format (as documented on the OR-Library page)::

    P                              number of test problems
    then for each problem:
    p seed                         problem number, seed used in the paper
    L W H                          container length, width, height
    n                              number of box types
    i l a w b h c count            one line per box type: type, then each dimension
                                   followed by a 0/1 flag "may be placed vertically",
                                   then the number of boxes of this type

``thpack8``/``thpack9`` use the same layout without the seed; the parser accepts a
header line with or without a seed (``seed`` is then ``None``).

Mapping to our model (`to_instance`)
------------------------------------
* One vehicle = the container (``max_payload`` very large, ``cost`` = 1, one available).
* One `Cargo` per box, ids ``T{type}-{k}``; ``stop`` = 1 (single stop, so no LIFO
  effect), ``weight`` = 0 because the data contains **no weights** (payload, load-on-top
  and centre-of-gravity checks are therefore trivial), ``max_load_on_top`` = 1e9,
  kind BOX, not fragile.
* Orientation: our model never tips a parcel; it only rotates it about the vertical axis.
  The box is therefore fixed in ONE vertical orientation: the dimension listed as height
  if its flag allows it to be vertical, otherwise the first dimension (length, width,
  height order) whose flag is 1. The other two dimensions keep their order as
  length/width with ``can_rotate=True``.

What is lost
------------
The original problems allow every orientation whose vertical dimension has flag 1 (up to
six orientations per box). We keep only the two orientations with the chosen vertical
dimension; the other permitted vertical orientations are discarded. Our packer therefore
solves a more constrained problem and can reach lower utilisation than methods that tip
boxes. In addition, the benchmark objective is the volume utilisation of ONE container
in which generally NOT all boxes fit, whereas this project minimises vehicles/cost with
all parcels loaded and a support rule (80 % base support) that the original instances do
not impose. Results are thus comparable to published BR numbers only in spirit, not
directly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .models import Cargo, CargoKind, Instance, Vehicle

BIG_PAYLOAD = 1e12  # the data has no weights, so payload never binds


@dataclass(frozen=True)
class BRBoxType:
    """One box type: dimensions, 'may be vertical' flags (same order) and count."""

    type_id: int
    dims: tuple[int, int, int]  # length, width, height as listed in the file
    vertical_ok: tuple[bool, bool, bool]
    count: int

    def mapped_dims(self) -> tuple[int, int, int]:
        """(length, width, height) used in our model (see module docstring)."""
        if self.vertical_ok[2]:
            v = 2
        elif any(self.vertical_ok):
            v = self.vertical_ok.index(True)
        else:
            raise ValueError(f"box type {self.type_id}: no dimension may be vertical")
        l, w = (self.dims[i] for i in range(3) if i != v)  # noqa: E741
        return l, w, self.dims[v]

    def allowed_orientations(self) -> list[tuple[int, int, int]]:
        """All (x, y, z) orientations permitted by the ORIGINAL data."""
        out = []
        for v in range(3):
            if self.vertical_ok[v]:
                a, b = (self.dims[i] for i in range(3) if i != v)
                out += [(a, b, self.dims[v]), (b, a, self.dims[v])]
        return out


@dataclass(frozen=True)
class BRProblem:
    """One Bischoff & Ratcliff test problem."""

    number: int
    seed: int | None
    container: tuple[int, int, int]  # length, width, height
    box_types: list[BRBoxType] = field(default_factory=list)
    set_id: int | None = None  # 1..7 for thpack1..7 if known

    @property
    def num_boxes(self) -> int:
        return sum(bt.count for bt in self.box_types)


def parse_thpack(text: str, set_id: int | None = None) -> list[BRProblem]:
    """Parse the text of a thpack file into its problems."""
    lines = [ln.split() for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("empty thpack file")
    pos = 0

    def ints(expected: tuple[int, ...]) -> list[int]:
        nonlocal pos
        if pos >= len(lines):
            raise ValueError("unexpected end of file")
        row = lines[pos]
        if len(row) not in expected:
            raise ValueError(f"line {pos + 1}: expected {expected} numbers, got {row}")
        pos += 1
        return [int(x) for x in row]

    (n_problems,) = ints((1,))
    problems = []
    for _ in range(n_problems):
        head = ints((1, 2))
        number, seed = head[0], (head[1] if len(head) == 2 else None)
        length, width, height = ints((3,))
        (n_types,) = ints((1,))
        types = []
        for _ in range(n_types):
            t, d1, f1, d2, f2, d3, f3, cnt = ints((8,))
            if any(f not in (0, 1) for f in (f1, f2, f3)):
                raise ValueError(f"line {pos}: orientation flags must be 0/1")
            types.append(BRBoxType(t, (d1, d2, d3), (bool(f1), bool(f2), bool(f3)), cnt))
        problems.append(BRProblem(number, seed, (length, width, height), types, set_id))
    if pos != len(lines):
        raise ValueError(f"trailing data after {n_problems} problems (line {pos + 1})")
    return problems


def load_thpack(path: str | Path) -> list[BRProblem]:
    """Read a thpack file; the set id is taken from a digit in the file name if present."""
    path = Path(path)
    m = re.search(r"(\d+)", path.stem)
    return parse_thpack(path.read_text(encoding="ascii"), int(m.group(1)) if m else None)


def to_instance(problem: BRProblem, name_prefix: str = "BR") -> Instance:
    """Convert a problem into a single-vehicle, single-stop `Instance` (see module docs)."""
    length, width, height = problem.container
    vehicle = Vehicle(
        id="C",
        name="BR container",
        length=length,
        width=width,
        height=height,
        max_payload=BIG_PAYLOAD,
        cost=1.0,
        available=1,
    )
    cargos = []
    for bt in problem.box_types:
        bl, bw, bh = bt.mapped_dims()
        for k in range(1, bt.count + 1):
            cargos.append(
                Cargo(
                    id=f"T{bt.type_id}-{k}",
                    length=bl,
                    width=bw,
                    height=bh,
                    weight=0.0,
                    stop=1,
                    fragile=False,
                    max_load_on_top=1e9,
                    can_rotate=True,
                    kind=CargoKind.BOX,
                )
            )
    set_part = "" if problem.set_id is None else str(problem.set_id)
    return Instance(f"{name_prefix}{set_part}-{problem.number}", 1, cargos, [vehicle])


def benchmark_instances(files: list[Path], limit: int | None = None) -> list[Instance]:
    """Instances of the first `limit` problems (all if None) of every file, in order."""
    out = []
    for f in files:
        out += [to_instance(p) for p in load_thpack(f)[:limit]]
    return out
