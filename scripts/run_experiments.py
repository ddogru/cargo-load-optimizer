"""Run the Phase 7 experiment suite and write CSV files to results/experiments/.

Experiments (parameters in configs/experiments.toml):

* E1 main         – first_fit vs extreme_points vs brkga vs sa on easy / medium / hard
* E2 convergence  – best objective after each evaluation (brkga, sa)
* E3 sensitivity  – fragile share, soft share, support ratio, load model (Extreme Points)
* E3b alpha       – price of one rehandling seen by the search (SA)
* E4 soft         – soft-parcel strategies A / B / C at several soft shares
* E5 objective    – BRKGA minimising the simple vs the monetised objective

Every plan is checked with the independent validator; the row stores the verdict.
Figures: scripts/make_figures.py. Usage:

    python scripts/run_experiments.py                 # everything (~15 min, 6 workers)
    python scripts/run_experiments.py --only main soft
"""

from __future__ import annotations

import argparse
import csv
import time
import tomllib
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from cargo_loading.generator import generate_level
from cargo_loading.kpi import compute_kpis
from cargo_loading.models import Instance
from cargo_loading.objective import ObjectiveConfig, evaluate
from cargo_loading.solution import Solution
from cargo_loading.solver import solve
from cargo_loading.validator import validate

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "experiments"
MONETIZED = ObjectiveConfig()


def _row(inst: Instance, sol: Solution, support_ratio: float = 0.8, **extra: Any) -> dict:
    """KPIs, monetised objective and validator verdict of one plan."""
    k = compute_kpis(inst, sol)
    z = evaluate(inst, k, MONETIZED)
    return {
        **extra,
        "instance": inst.name,
        "n_parcels": len(inst.cargos),
        "valid": validate(inst, sol, support_ratio=support_ratio, allow_unassigned=True).is_valid,
        "unassigned": k.n_unassigned,
        "vehicles": k.n_vehicles,
        "fleet": "+".join(sorted(lv.vehicle_id for lv in sol.loads)),
        "cost": k.total_cost,
        "volume_util": round(k.volume_utilization, 4),
        "weight_util": round(k.weight_utilization, 4),
        "rehandling": k.rehandling,
        "cog_dev": round(k.cog_deviation, 4),
        "z": round(z.total, 2),
        "z_rehandling": round(z.rehandling, 2),
        "z_cog": round(z.cog, 2),
        "time_s": round(sol.runtime_s, 3),
    }


# ---------------------------------------------------------------- task functions
# (top level so that they can run in worker processes)


def task_main(level: str, seed: int, method: str, evals: int) -> list[dict]:
    inst = generate_level(level, seed)
    sol = solve(inst, method, seed=seed, max_evals=evals)
    return [_row(inst, sol, level=level, seed=seed, method=method, evals=evals)]


def task_convergence(level: str, seed: int, method: str, evals: int) -> list[dict]:
    inst = generate_level(level, seed)
    sol = solve(inst, method, seed=seed, max_evals=evals)
    rows = []
    for k, entry in enumerate(sol.meta.get("search_log", [])):
        fleet = "+".join(f"{n}x{v}" for v, n in sorted(entry["fleet"].items()))
        for ev, z in entry["history"]:
            rows.append(
                {"level": level, "seed": seed, "method": method, "phase": k, "fleet": fleet,
                 "evaluation": ev, "best_z": round(z, 2), "budget": entry["evaluations"]}
            )  # fmt: skip
    return rows


def task_sensitivity(level: str, seed: int, param: str, value: Any) -> list[dict]:
    support = 0.8
    if param == "support_ratio":
        inst, support = generate_level(level, seed), float(value)
    elif param == "load_model":
        inst = generate_level(level, seed, load_model=value)
    else:
        inst = generate_level(level, seed, **{param: value})
    sol = solve(inst, "extreme_points", seed=seed, support_ratio=support)
    return [_row(inst, sol, support, level=level, seed=seed, param=param, value=value)]


def task_soft(level: str, seed: int, soft_ratio: float, strategy: str) -> list[dict]:
    inst = generate_level(level, seed, soft_ratio=soft_ratio)
    sol = solve(inst, "extreme_points", seed=seed, soft_strategy=strategy)
    return [_row(inst, sol, level=level, seed=seed, soft_ratio=soft_ratio, strategy=strategy)]


def task_alpha(level: str, seed: int, method: str, evals: int, minutes: float) -> list[dict]:
    inst = generate_level(level, seed)
    cfg = ObjectiveConfig(minutes_per_rehandling=minutes)
    sol = solve(inst, method, seed=seed, max_evals=evals, objective=cfg)
    z_alpha = evaluate(inst, compute_kpis(inst, sol), cfg).total  # Z under the alpha searched
    return [
        _row(inst, sol, level=level, seed=seed, method=method, alpha=cfg.alpha, z_alpha=z_alpha)
    ]


def task_objective(level: str, seed: int, mode: str, evals: int) -> list[dict]:
    inst = generate_level(level, seed)
    sol = solve(inst, "brkga", seed=seed, max_evals=evals, objective=ObjectiveConfig(mode=mode))
    return [_row(inst, sol, level=level, seed=seed, mode=mode, evals=evals)]


# ------------------------------------------------------------------------ driver


def plan(cfg: dict, only: set[str]) -> dict[str, list[tuple[Callable, tuple]]]:
    tasks: dict[str, list[tuple[Callable, tuple]]] = {}
    if "main" in only:
        m = cfg["main"]
        tasks["main"] = [
            (task_main, (lv, s, meth, m["evals"]))
            for lv in ("easy", "medium", "hard")
            for s in m[f"{lv}_seeds"]
            for meth in m["methods"]
        ]
    if "convergence" in only:
        c = cfg["convergence"]
        tasks["convergence"] = [
            (task_convergence, (c["level"], s, meth, c["evals"]))
            for s in c["seeds"]
            for meth in c["methods"]
        ]
    if "sensitivity" in only:
        c = cfg["sensitivity"]
        tasks["sensitivity"] = [
            (task_sensitivity, (c["level"], s, p, v))
            for p in ("fragile_ratio", "soft_ratio", "support_ratio", "load_model")
            for v in c[p]
            for s in c["seeds"]
        ]
    if "soft" in only:
        c = cfg["soft"]
        tasks["soft"] = [
            (task_soft, (c["level"], s, r, st))
            for r in c["soft_ratio"]
            for st in c["strategies"]
            for s in c["seeds"]
        ]
    if "alpha" in only:
        c = cfg["alpha"]
        tasks["alpha"] = [
            (task_alpha, (c["level"], s, c["method"], c["evals"], m))
            for m in c["minutes_per_rehandling"]
            for s in c["seeds"]
        ]
    if "objective" in only:
        c = cfg["objective"]
        tasks["objective"] = [
            (task_objective, (c["level"], s, mode, c["evals"]))
            for mode in c["modes"]
            for s in c["seeds"]
        ]
    return tasks


def main() -> None:
    names = ["main", "convergence", "sensitivity", "alpha", "soft", "objective"]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--config", type=Path, default=ROOT / "configs" / "experiments.toml")
    ap.add_argument("--only", nargs="+", choices=names, default=names)
    ap.add_argument("--workers", type=int, help="override [run] workers")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    cfg = tomllib.loads(args.config.read_text(encoding="utf-8"))
    workers = args.workers or cfg["run"]["workers"]
    args.out.mkdir(parents=True, exist_ok=True)

    for name, tasks in plan(cfg, set(args.only)).items():
        t0 = time.perf_counter()
        rows: list[tuple[int, list[dict]]] = []
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(fn, *a): i for i, (fn, a) in enumerate(tasks)}
            for done, fut in enumerate(as_completed(futures), 1):
                rows.append((futures[fut], fut.result()))
                print(f"[{name}] {done}/{len(tasks)}", flush=True)
        flat = [r for _, rs in sorted(rows, key=lambda t: t[0]) for r in rs]  # stable order
        path = args.out / f"{name}.csv"
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(flat[0]))
            w.writeheader()
            w.writerows(flat)
        invalid = sum(1 for r in flat if r.get("valid") is False)
        shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        print(f"[{name}] wrote {shown}: {len(flat)} rows, "
              f"{invalid} invalid, {time.perf_counter() - t0:.0f} s")  # fmt: skip


if __name__ == "__main__":
    main()
