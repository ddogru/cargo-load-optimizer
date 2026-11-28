# cargo-load-optimizer

[![CI](https://github.com/ddogru/cargo-load-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/ddogru/cargo-load-optimizer/actions/workflows/ci.yml)

Assigns parcels to vehicles and plans their 3D placement inside each vehicle for a
**given delivery route**, so that parcels for the first stops sit near the rear door.

> **Status: work in progress (Phase 1 of 9 — model, validator, KPIs, objective).**
> No placement algorithm exists yet, so there are no results to report.
> Results tables will be added once they are actually measured.

## Problem

Input: a list of parcels (dimensions, weight, delivery stop, fragile, max load on top,
rotatable, box/soft), a heterogeneous fleet (inner dimensions, payload, trip cost) and the
order of stops on the route. The route itself is an input; only the stop order is used.

Output: which vehicle(s) to use, which parcel goes to which vehicle, and the position and
orientation of every parcel inside it.

In the literature this is the **route-fixed subproblem of the 3L-CVRP** (capacitated vehicle
routing with three-dimensional loading constraints): heterogeneous-fleet 3D bin packing with a
LIFO (*last in, first out*) / delivery-order constraint.

Coordinate system (fixed for the whole project): `x` = vehicle length (0 = cab wall,
`length` = rear door), `y` = width, `z` = height. Units: cm and kg. A parcel for an earlier
stop (smaller stop number) should be closer to the door (larger `x`).

See [docs/PROBLEM_DEFINITION.md](docs/PROBLEM_DEFINITION.md) for the full definition and
[docs/GLOSSARY.md](docs/GLOSSARY.md) for the terms used.

## Planned approach

| Layer | Method |
|---|---|
| Validator | Independent checker for every hard constraint; all tests rely on it |
| Placement | Baseline first-fit + LIFO-aware Extreme Points heuristic |
| Optimisation | Biased random-key genetic algorithm and simulated annealing over packing order/orientation |
| Exact | OR-Tools CP-SAT model for small instances, to report the optimality gap |
| Fleet | Minimum-cost vehicle set from volume/weight bounds, with a repack-and-upgrade feedback loop |
| Soft parcels | (C) virtual enclosing box vs (B) reserved zone, compared experimentally |

```mermaid
flowchart LR
    I[Instance JSON / generator] --> F[Fleet selection]
    F --> P[Placement heuristic]
    M[Metaheuristic: BRKGA / SA] --> P
    P --> V[Validator]
    V -- infeasible --> F
    V --> K[KPIs + objective]
    K --> O[Plan JSON / Plotly 3D / Streamlit / API]
```

## Installation

Requires Python 3.11+.

```bash
git clone https://github.com/ddogru/cargo-load-optimizer.git
cd cargo-load-optimizer
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Usage (current)

```python
from cargo_loading import (
    LoadedVehicle,
    Placement,
    Solution,
    compute_kpis,
    evaluate,
    generate_instance,
    load_config,
    validate,
)
from cargo_loading.schemas import load_instance

inst = generate_instance(n_cargos=30, n_stops=5, seed=42)
inst.to_json("example.json")
inst = load_instance("example.json")  # validated load (pydantic)

# A hand-made plan: first parcel on the floor of a panel van, at the cab wall.
c = inst.cargos[0]
sol = Solution(
    inst.name,
    loads=[LoadedVehicle("V1#1", "V1", [Placement.of(c, 0, 0, 0)])],
    unassigned=[x.id for x in inst.cargos[1:]],
)

report = validate(inst, sol, allow_unassigned=True)
print(report.is_valid, report.summary())
kpis = compute_kpis(inst, sol)
print(evaluate(inst, kpis, load_config()))  # cost / rehandling / CoG / unassigned terms in TL
```

JSON Schemas for input and output are in [docs/schemas/](docs/schemas/)
(regenerate with `python -m cargo_loading.schemas docs/schemas`).

Run the checks:

```bash
pytest
ruff check . && ruff format --check .
```

## Project layout

```
src/cargo_loading/   core package (no UI code)
  models.py          input data model (parcels, vehicles, instance)
  solution.py        output data model (placements per vehicle)
  schemas.py         pydantic schemas for files / API, JSON Schema export
  validator.py       independent hard-constraint checker
  kpi.py             KPIs incl. rehandling and centre-of-gravity deviation
  objective.py       objective function (monetised / simple), TOML config
  generator.py       seeded synthetic instance generator
configs/             objective parameters (default.toml)
tests/               pytest suite
docs/                problem definition, algorithms, results, glossary, JSON schemas
.github/workflows/   CI (lint + format + tests on Python 3.11 and 3.12)
```

## Dependencies

Each dependency is added only when a phase needs it, with the reason recorded here.

| Package | Scope | Why |
|---|---|---|
| pydantic | runtime | Validates JSON input/output at the system boundary with clear error messages and exports JSON Schema (API-first). Algorithms keep using plain dataclasses, so there is no validation overhead in inner loops. |
| pytest | dev | De-facto standard Python test runner; simple fixtures (`tmp_path`). |
| ruff | dev | One fast tool for linting, import sorting and formatting (replaces flake8 + isort + black). |
| hatchling | build | Minimal, standards-based build backend for the `src/` layout. |

## Assumptions and limits

- All parcels are rectangular boxes with known dimensions; edges are axis-parallel.
- Parcels are never tipped over: height always stays on the `z` axis. Rotation means a
  90° turn in the horizontal plane.
- A parcel above the floor needs ≥ 80 % of its base supported (configurable); weight on a
  parcel is propagated down through contact faces in proportion to contact area.
- Rehandling cost (20 TL per move) and the CoG penalty are **assumptions** set in
  `configs/default.toml`, not measured operator data.
- Fleet values in the generator (panel van, light truck, truck) are **approximate examples**,
  not data from a real operator.

## Roadmap

- [x] Phase 0 — project skeleton: packaging, CI, tests, docs structure
- [x] Phase 1 — data model, JSON schemas, validator, KPIs, objective config
- [ ] Phase 2 — placement: baseline first-fit + LIFO-aware Extreme Points
- [ ] Phase 3 — fleet selection with feedback loop; soft-parcel strategies B and C
- [ ] Phase 4 — metaheuristics (BRKGA, simulated annealing)
- [ ] Phase 5 — exact CP-SAT model and optimality gap
- [ ] Phase 6 — difficulty levels and Bischoff & Ratcliff benchmark loader
- [ ] Phase 7 — reproducible experiments, results tables and plots
- [ ] Phase 8 — Plotly 3D view and Streamlit demo
- [ ] Phase 9 — optional FastAPI `/optimize` endpoint, final documentation

**Future work (out of scope):** route generation, time windows, axle-load limits,
incompatible cargo types, irregularly shaped parcels.

## License

MIT
