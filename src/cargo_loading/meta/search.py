"""Glue between the fleet selection and the metaheuristics.

Plan of `improve`:

1. Solve with the greedy Extreme Points heuristic and the fleet feedback loop. Its fleet
   `F0` and its plan are the starting point (and the fallback).
2. Run the metaheuristic on `F0`. Because unused vehicles cost nothing, a better loading
   order that empties the last vehicle already lowers the cost.
3. *Downsizing:* also try up to `downsize_tries` cheaper fleets – the most expensive ones
   that are still cheaper than `F0`, i.e. the closest alternatives – that pass the
   volume/weight lower bound and the shape cut. The greedy heuristic failed on them; a
   better order may succeed. They get the rest of the evaluation budget.
4. Return the best plan over all fleets (lowest monetised Z). Incomplete plans pay γ per
   parcel left behind, so they cannot win against a complete one.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from ..fleet import cheapest_fleets, fits_empty, shapes_fit
from ..kpi import compute_kpis
from ..models import Instance, Vehicle
from ..objective import ObjectiveConfig, evaluate
from ..solution import Solution
from .decoder import Decoded, Decoder

# A search function: (decoder, seed, budget in evaluations, time limit) -> best Decoded
Search = Callable[[Decoder, int, int, float | None], tuple[Decoded, list[tuple[int, float]]]]


def improve(
    instance: Instance,
    start: Solution,
    search: Search,
    *,
    max_evals: int = 300,
    time_limit: float | None = None,
    seed: int = 0,
    downsize_tries: int = 2,
    main_share: float = 0.6,
    config: ObjectiveConfig | None = None,
    support_ratio: float = 0.8,
    soft_strategy: str = "individual",
) -> Solution:
    cfg = config or ObjectiveConfig()
    by_id = instance.vehicle_by_id()
    f0: list[Vehicle] = [by_id[lv.vehicle_id] for lv in start.loads]
    f0_cost = sum(v.cost for v in f0)
    if not f0:
        return start

    alternatives = _cheaper_fleets(instance, f0_cost, downsize_tries)
    budgets = [max_evals]
    if alternatives:
        main = int(max_evals * main_share)
        rest = (max_evals - main) // len(alternatives)
        budgets = [main] + [rest] * len(alternatives)

    t0 = time.perf_counter()
    start_z = evaluate(instance, compute_kpis(instance, start), cfg).total
    best_z, best_sol = start_z, start
    log = []
    for fleet, budget in zip([f0, *alternatives], budgets, strict=True):
        left = None if time_limit is None else max(0.0, time_limit - (time.perf_counter() - t0))
        if budget <= 0 or left == 0.0:
            break
        dec = Decoder(instance, list(fleet), cfg, support_ratio, soft_strategy)
        found, history = search(dec, seed, budget, left)
        log.append(
            {
                "fleet": _counts(fleet),
                "evaluations": dec.evaluations,
                "best_z": round(found.z, 2),
                "complete": not found.solution.unassigned,
                "history": history,
            }
        )
        if found.z < best_z - 1e-9:
            best_z, best_sol = found.z, found.solution

    return Solution(
        instance_name=instance.name,
        loads=best_sol.loads,
        unassigned=best_sol.unassigned,
        meta={"start_z": round(start_z, 2), "best_z": round(best_z, 2), "search_log": log},
    )


def _counts(vehicles: list[Vehicle]) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in vehicles:
        out[v.id] = out.get(v.id, 0) + 1
    return out


def _cheaper_fleets(instance: Instance, below: float, k: int) -> list[list[Vehicle]]:
    """Up to `k` fleets cheaper than `below`, most expensive first (closest to F0)."""
    if k <= 0:
        return []
    types = [v for v in instance.vehicles if v.available is None or v.available > 0]
    loadable = [c for c in instance.cargos if any(fits_empty(c, v) for v in types)]
    volume = sum(c.volume for c in loadable)
    weight = sum(c.weight for c in loadable)
    fleets = [
        f
        for f in cheapest_fleets(types, volume, weight, fill=1.0)
        if f.cost < below - 1e-9 and shapes_fit(f, loadable)
    ]
    fleets.sort(key=lambda f: -f.cost)
    return [f.vehicles() for f in fleets[:k]]
