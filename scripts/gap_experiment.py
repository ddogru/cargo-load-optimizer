"""Optimality-gap experiment: heuristics vs the exact CP-SAT model on small instances.

Two instance families, both seeded and reproducible:

* **roomy** – the default generator and fleet; 6–8 parcels always fit one panel van, so
  only blocking pairs and centre of gravity can differ.
* **tight** – the same kind of parcels, but the only vehicle type is a scaled-down van
  ("mini", 1 000 TL) whose volume is the parcel volume divided by `fill` (default 0.6),
  never smaller than the largest parcel. Here a weak packer needs a second vehicle,
  which shows up as a large cost gap.

Every plan is scored with the same linear objective Z_lin (see `cargo_loading.exact`).
Instances where the exact model cannot prove a single-vehicle optimum (INFEASIBLE in one
vehicle, or time limit) are reported but excluded from the gap statistics.

Usage:  python scripts/gap_experiment.py --out results/gap.csv
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
from dataclasses import replace
from pathlib import Path

from cargo_loading.exact import gap, linear_objective, solve_exact
from cargo_loading.generator import DEFAULT_FLEET, generate_instance
from cargo_loading.models import Instance, Vehicle
from cargo_loading.solver import solve
from cargo_loading.validator import validate

METHODS = ("first_fit", "extreme_points", "brkga", "sa")


def tight_instance(inst: Instance, fill: float) -> Instance:
    """Replace the fleet with one scaled van holding the parcels at about `fill`."""
    van = DEFAULT_FLEET[0]
    scale = (inst.total_volume() / fill / van.volume) ** (1 / 3)
    longest = max(max(c.length, c.width) for c in inst.cargos)
    widest = max(min(c.length, c.width) for c in inst.cargos)
    tallest = max(c.height for c in inst.cargos)
    mini = Vehicle(
        "M",
        "mini",
        length=max(math.ceil(van.length * scale), longest),
        width=max(math.ceil(van.width * scale), widest),
        height=max(math.ceil(van.height * scale), tallest),
        max_payload=van.max_payload,
        cost=1000,
    )
    return replace(inst, name=inst.name + "_tight", vehicles=[mini])


def run(sizes: list[int], seeds: list[int], fill: float, evals: int, limit: float) -> list[dict]:
    rows = []
    for family in ("roomy", "tight"):
        for n in sizes:
            for seed in seeds:
                base = generate_instance(n_cargos=n, n_stops=3, seed=seed)
                inst = base if family == "roomy" else tight_instance(base, fill)
                ex = solve_exact(inst, time_limit=limit)
                row = {
                    "family": family,
                    "n": n,
                    "seed": seed,
                    "exact_status": ex.status,
                    "exact_vehicle": ex.vehicle_id,
                    "exact_valid": ex.valid,
                    "exact_z": round(ex.z_lin, 2) if ex.z_lin is not None else "",
                    "exact_time_s": round(ex.runtime_s, 2),
                }
                for m in METHODS:
                    sol = solve(inst, m, seed=seed, max_evals=evals)
                    assert validate(inst, sol, allow_unassigned=True).is_valid
                    z = linear_objective(inst, sol)
                    row[f"{m}_z"] = round(z, 2)
                    row[f"{m}_vehicles"] = len(sol.loads)
                    row[f"{m}_unassigned"] = len(sol.unassigned)
                    row[f"{m}_time_s"] = round(sol.runtime_s, 2)
                    row[f"{m}_gap"] = round(gap(z, ex.z_lin), 4) if ex.status == "OPTIMAL" else ""
                rows.append(row)
                print(
                    family, n, seed, ex.status, row["exact_z"],
                    {m: row[f"{m}_gap"] for m in METHODS}, flush=True,
                )  # fmt: skip
    return rows


def summary(rows: list[dict]) -> str:
    lines = [
        "| family | instances (optimal) | method | mean gap | max gap | gap = 0 "
        "| complete 1-vehicle plans | mean time (s) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for family in ("roomy", "tight"):
        fam = [r for r in rows if r["family"] == family]
        opt = [r for r in fam if r["exact_status"] == "OPTIMAL"]
        for m in ("exact", *METHODS):
            if m == "exact":
                t = statistics.mean(r["exact_time_s"] for r in fam)
                lines.append(
                    f"| {family} | {len(fam)} ({len(opt)}) | CP-SAT | 0 | 0 | – "
                    f"| {len(opt)}/{len(opt)} | {t:.2f} |"
                )
                continue
            gaps = [r[f"{m}_gap"] for r in opt]
            if not gaps:
                continue
            t = statistics.mean(r[f"{m}_time_s"] for r in fam)
            zero = sum(1 for g in gaps if abs(g) < 1e-9)
            # the optimum uses one vehicle and loads everything; how often did the method?
            one = sum(1 for r in opt if r[f"{m}_vehicles"] == 1 and r[f"{m}_unassigned"] == 0)
            lines.append(
                f"| {family} | {len(fam)} ({len(opt)}) | {m} | {statistics.mean(gaps):.1%} "
                f"| {max(gaps):.1%} | {zero}/{len(gaps)} | {one}/{len(opt)} | {t:.2f} |"
            )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--sizes", type=int, nargs="+", default=[6, 8])
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(5)))
    ap.add_argument("--fill", type=float, default=0.6, help="tight family: parcel/vehicle volume")
    ap.add_argument("--evals", type=int, default=100, help="budget for brkga / sa")
    ap.add_argument("--limit", type=float, default=60.0, help="CP-SAT time limit (s)")
    ap.add_argument("--out", type=Path, default=Path("results/gap.csv"))
    args = ap.parse_args()

    rows = run(args.sizes, args.seeds, args.fill, args.evals, args.limit)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    table = summary(rows)
    args.out.with_suffix(".md").write_text(table + "\n", encoding="utf-8")
    print(table)


if __name__ == "__main__":
    main()
