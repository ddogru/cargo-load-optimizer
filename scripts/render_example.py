"""Render the README example: a hand-made, valid 12-parcel plan in a panel van.

Run:  python scripts/render_example.py   (needs the viz extra: pip install -e ".[viz]")
Writes docs/img/example_plan.html. The plan is LIFO-ordered by construction: stop 1
sits at the rear door, stop 3 against the cab wall, so rehandling is 0.
"""

from __future__ import annotations

import sys
from pathlib import Path

from cargo_loading import Cargo, CargoKind, Instance, LoadedVehicle, Placement, Solution, validate
from cargo_loading.generator import DEFAULT_FLEET
from cargo_loading.viz import plot_load_plan, save_html

OUT = Path(__file__).resolve().parents[1] / "docs" / "img" / "example_plan.html"


def build() -> tuple[Instance, Solution]:
    """Instance + plan: three 100 cm deep zones (one per stop), two layers each."""
    van = next(v for v in DEFAULT_FLEET if v.id == "V1")  # 300 x 170 x 170 cm panel van
    soft = CargoKind.SOFT
    cargos = [
        # stop 3 -> zone x 0..100 (cab side, unloaded last)
        Cargo("P01", 100, 85, 80, 60, stop=3),
        Cargo("P02", 100, 85, 80, 55, stop=3),
        Cargo("P03", 100, 85, 60, 25, stop=3, fragile=True, max_load_on_top=10),
        Cargo("P04", 90, 80, 50, 20, stop=3),
        # stop 2 -> zone x 100..200
        Cargo("P05", 100, 85, 70, 45, stop=2),
        Cargo("P06", 100, 85, 70, 40, stop=2),
        Cargo("P07", 80, 80, 40, 6, stop=2, kind=soft),
        Cargo("P08", 60, 50, 40, 8, stop=2, fragile=True, max_load_on_top=5),
        # stop 1 -> zone x 200..300 (door side, unloaded first)
        Cargo("P09", 90, 85, 60, 35, stop=1),
        Cargo("P10", 85, 90, 60, 30, stop=1),  # placed rotated: 90 long, 85 wide
        Cargo("P11", 80, 70, 30, 5, stop=1, kind=soft),
        Cargo("P12", 50, 40, 30, 6, stop=1, fragile=True, max_load_on_top=5),
    ]
    c = {k.id: k for k in cargos}
    placements = [
        Placement.of(c["P01"], 0, 0, 0),
        Placement.of(c["P02"], 0, 85, 0),
        Placement.of(c["P03"], 0, 0, 80),
        Placement.of(c["P04"], 0, 85, 80),
        Placement.of(c["P05"], 100, 0, 0),
        Placement.of(c["P06"], 100, 85, 0),
        Placement.of(c["P07"], 100, 0, 70),
        Placement.of(c["P08"], 100, 85, 70),
        Placement.of(c["P09"], 200, 0, 0),
        Placement.of(c["P10"], 200, 85, 0, rotated=True),
        Placement.of(c["P11"], 200, 0, 60),
        Placement.of(c["P12"], 200, 85, 60),
    ]
    instance = Instance("readme-example", 3, cargos, [van])
    solution = Solution(
        "readme-example", loads=[LoadedVehicle("V1#1", "V1", placements)], algorithm="hand-made"
    )
    return instance, solution


def main() -> int:
    instance, solution = build()
    report = validate(instance, solution)
    if not report.is_valid:
        print(f"example plan is invalid: {report.summary()}", file=sys.stderr)
        return 1
    save_html(plot_load_plan(instance, solution), OUT)
    print(f"valid plan, wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
