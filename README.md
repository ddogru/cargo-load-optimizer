# cargo-load-optimizer

[![CI](https://github.com/ddogru/cargo-load-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/ddogru/cargo-load-optimizer/actions/workflows/ci.yml)

Assigns parcels to vehicles and plans their 3D placement inside each vehicle for a
**given delivery route**, so that parcels for the first stops sit near the rear door.

> **Status: work in progress (Phase 6 of 9 — difficulty levels, literature benchmark).**
> The systematic experiment (many instances, seeds, all methods) comes in Phase 7;
> only a single demo run is shown below.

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
| Placement | Baseline first-fit + LIFO-aware Extreme Points heuristic (implemented) |
| Optimisation | Biased random-key genetic algorithm and simulated annealing over packing order/orientation, incl. trying cheaper fleets (implemented, first comparison in [ALGORITHMS.md §10](docs/ALGORITHMS.md#10-simulated-annealing-sa)) |
| Exact | OR-Tools CP-SAT model for small instances, to report the optimality gap (implemented, results in [docs/RESULTS.md](docs/RESULTS.md)) |
| Fleet | Minimum-cost vehicle set from volume/weight bounds, with a repack-and-upgrade feedback loop (implemented) |
| Soft parcels | (A) individual vs (B) reserved zone vs (C) virtual enclosing box (implemented, first comparison in [ALGORITHMS.md §7](docs/ALGORITHMS.md#7-soft-parcel-strategies)) |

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

## Demo run (single instance, measured)

`python run_demo.py --n 150` – 150 synthetic parcels, 5 stops, seed 42, automatic fleet
selection (panel van 1 500 TL, light truck 2 400 TL, truck 4 200 TL per trip):

| method | valid | vehicles | rehandling | CoG D | Z (TL) | time |
|---|---|---|---|---|---|---|
| first_fit (random order) | yes | truck + van | 207 | 0.12 | 9 857 | 1.2 s |
| extreme_points (LIFO-aware) | yes | truck + van | 0 | 0.14 | 5 721 | 1.5 s |

Both find the same fleet after three attempts of the feedback loop (light truck → truck →
truck + van); the difference is rehandling at 20 TL each. One instance only – not a
general claim; Phase 7 runs the systematic experiment. Interactive 3D views:
[hand-made example](docs/img/example_plan.html) ·
[this demo run](docs/img/demo_plan.html) (download and open in a browser; colour = stop,
thick black outline = fragile, translucent dashed = soft).

## Optimality gap (small instances, measured)

On 6–8 parcel instances CP-SAT proves the optimum. When the parcels fit easily, all
methods choose the right vehicle and lose only 3–6 % on centre of gravity. On *tight*
instances the greedy heuristic needed a second vehicle on 5 of 6 instances where one was
provably enough; BRKGA / SA (100 evaluations) recovered the single vehicle on 3 / 2 of
them. Details and the full table: [docs/RESULTS.md](docs/RESULTS.md).

## Data

Synthetic instances with three difficulty levels (easy / medium / hard – the hard level
has 150–300 parcels filling ~92 % of a light truck's volume) and a loader for the
Bischoff & Ratcliff (1995) container-loading benchmark (OR-Library thpack1–7, downloaded
on demand). On the benchmark the Extreme Points heuristic reaches 73–80 % mean volume
utilisation (first 10 problems of each set); on the synthetic data, soft parcels,
load-on-top limits and the delivery order bring it down to ~30 %. See
[docs/DATA.md](docs/DATA.md).

## Installation

Requires Python 3.11+.

```bash
git clone https://github.com/ddogru/cargo-load-optimizer.git
cd cargo-load-optimizer
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,viz,exact]"   # viz = Plotly 3D views, exact = OR-Tools CP-SAT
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

Command-line demo (generate, solve, validate, print KPIs; metaheuristics are opt-in
because they take seconds to minutes):

```bash
python run_demo.py --n 150 --vehicle V1 --html plan.html
python run_demo.py --n 60 --methods extreme_points brkga sa --evals 200
```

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
  generator.py       seeded synthetic generator + difficulty levels
  benchmarks.py      Bischoff & Ratcliff (OR-Library thpack) loader
  packing/           single-vehicle heuristics: first-fit baseline, Extreme Points,
                     soft-parcel strategies
  fleet.py           minimum-cost fleet enumeration + feedback loop
  meta/              random-key decoder, BRKGA, simulated annealing, fleet downsizing
  exact.py           CP-SAT model for small instances, linear objective, gap
  solver.py          instance -> complete Solution
  viz.py             Plotly 3D load plan (optional dependency)
run_demo.py          command-line demo
scripts/             helper scripts (README example, optimality-gap experiment)
results/             measured experiment outputs (CSV + Markdown tables)
data/instances/      example instances (easy / medium / hard, seed 0)
data/benchmarks/     benchmark notes; raw files are downloaded, not committed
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
| numpy | runtime | Vectorised feasibility checks: all candidate positions of a parcel are tested against all placed boxes in one array operation, which makes the heuristics fast enough to be called thousands of times by the metaheuristics. |
| ortools | optional `[exact]` | Google's CP-SAT solver: free, strong on scheduling/packing-type models with Boolean disjunctions, and proves optimality on small instances. Optional because only the gap experiment needs it. |
| plotly | optional `[viz]` | Interactive 3D load plans that open in any browser; optional so the core package stays light. |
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
  not data from a real operator. All parcel data is synthetic or from a public benchmark;
  see [docs/DATA.md](docs/DATA.md).

## Roadmap

- [x] Phase 0 — project skeleton: packaging, CI, tests, docs structure
- [x] Phase 1 — data model, JSON schemas, validator, KPIs, objective config
- [x] Phase 2 — placement: baseline first-fit + LIFO-aware Extreme Points
- [x] Phase 3 — fleet selection with feedback loop; soft-parcel strategies B and C
- [x] Phase 4 — metaheuristics (BRKGA, simulated annealing)
- [x] Phase 5 — exact CP-SAT model and optimality gap
- [x] Phase 6 — difficulty levels and Bischoff & Ratcliff benchmark loader
- [ ] Phase 7 — reproducible experiments, results tables and plots
- [ ] Phase 8 — Plotly 3D view and Streamlit demo
- [ ] Phase 9 — optional FastAPI `/optimize` endpoint, final documentation

**Future work (out of scope):** route generation, time windows, axle-load limits,
incompatible cargo types, irregularly shaped parcels.

## License

MIT
