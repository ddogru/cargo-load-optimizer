# cargo-load-optimizer

[![CI](https://github.com/ddogru/cargo-load-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/ddogru/cargo-load-optimizer/actions/workflows/ci.yml)

Assigns parcels to vehicles and plans their 3D placement inside each vehicle for a
**given delivery route**, so that parcels for the first stops sit near the rear door.

> **Status: work in progress (Phase 0 of 9 — project skeleton).**
> Only the data model and the synthetic instance generator exist so far.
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
from cargo_loading import generate_instance, Instance

inst = generate_instance(n_cargos=30, n_stops=5, seed=42)
print(len(inst.cargos), round(inst.total_volume(), 2), "m3")
inst.to_json("example.json")
same = Instance.from_json("example.json")
```

Run the checks:

```bash
pytest
ruff check . && ruff format --check .
```

## Project layout

```
src/cargo_loading/   core package (no UI code)
tests/               pytest suite
docs/                problem definition, algorithms, results, glossary
.github/workflows/   CI (lint + format + tests on Python 3.11 and 3.12)
```

## Dependencies

Each dependency is added only when a phase needs it, with the reason recorded here.

| Package | Scope | Why |
|---|---|---|
| pytest | dev | De-facto standard Python test runner; simple fixtures (`tmp_path`). |
| ruff | dev | One fast tool for linting, import sorting and formatting (replaces flake8 + isort + black). |
| hatchling | build | Minimal, standards-based build backend for the `src/` layout. |

## Assumptions and limits

- All parcels are rectangular boxes with known dimensions; edges are axis-parallel.
- Parcels are never tipped over: height always stays on the `z` axis. Rotation means a
  90° turn in the horizontal plane.
- Fleet values in the generator (panel van, light truck, truck) are **approximate examples**,
  not data from a real operator.

## Roadmap

- [x] Phase 0 — project skeleton: packaging, CI, tests, docs structure
- [ ] Phase 1 — data model, JSON schemas, validator, KPIs, objective config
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
