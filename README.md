# cargo-load-optimizer

[![CI](https://github.com/ddogru/cargo-load-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/ddogru/cargo-load-optimizer/actions/workflows/ci.yml)

Assigns parcels to vehicles and plans their 3D placement inside each vehicle for a
**given delivery route**, so that parcels for the first stops sit near the rear door.

Heuristics, metaheuristics and an exact model are compared on reproducible experiments;
every plan is checked by an independent validator. Includes a Streamlit demo and a small
HTTP API.

![Streamlit demo](docs/img/app_screenshot.jpg)

## Problem

Input: a list of parcels (dimensions, weight, delivery stop, fragile, max load on top,
rotatable, box/soft), a heterogeneous fleet (inner dimensions, payload, trip cost) and the
order of stops on the route. The route itself is an input; only the stop order is used.

Output: which vehicle(s) to use, which parcel goes to which vehicle, and the position and
orientation of every parcel inside it.

In the literature this is the **route-fixed subproblem of the 3L-CVRP** (capacitated vehicle
routing with three-dimensional loading constraints): heterogeneous-fleet 3D bin packing with a
LIFO (*last in, first out*) delivery-order requirement. Here LIFO is a **soft** constraint:
a plan may require moving a parcel at a stop (*rehandling*), which costs money, instead of
being forbidden outright as in much of the literature.

Coordinate system: `x` = vehicle length (0 = cab wall, `length` = rear door), `y` = width,
`z` = height; cm and kg. A parcel for an earlier stop should be closer to the door.

**Hard constraints** (checked by the validator): inside the vehicle, no overlap, ≥ 80 % of
the base supported, payload, load on top ≤ `max_load_on_top`, nothing on soft parcels,
no rotation where forbidden. **Objective** in TL (Turkish lira, illustrative values):

```
Z = trip costs + 20 TL × rehandlings + 150 TL × CoG deviation + 4 620 TL × parcels left behind
```

Details: [docs/PROBLEM_DEFINITION.md](docs/PROBLEM_DEFINITION.md) ·
terms: [docs/GLOSSARY.md](docs/GLOSSARY.md).

## Approach

| Layer | Method | Docs |
|---|---|---|
| Validator | Independent checker for every hard constraint; all tests rely on it | [ALGORITHMS §1](docs/ALGORITHMS.md#1-validator-reference-checker) |
| Placement | Baseline first-fit (random order) and LIFO-aware Extreme Points heuristic | [§4–5](docs/ALGORITHMS.md#4-baseline-first-fit-placement) |
| Fleet | Minimum-cost vehicle set from volume/weight bounds, with a repack-and-upgrade feedback loop | [§6](docs/ALGORITHMS.md#6-fleet-selection-and-feedback-loop) |
| Soft parcels | (A) individual, (B) reserved zone, (C) virtual enclosing box | [§7](docs/ALGORITHMS.md#7-soft-parcel-strategies), [RESULTS E4](docs/RESULTS.md#e4--soft-parcel-strategies-extreme-points-medium-level-5-seeds) |
| Optimisation | BRKGA and simulated annealing over loading order, orientation and stop mixing; also try cheaper fleets | [§8–10](docs/ALGORITHMS.md#8-metaheuristics-shared-decoder-and-fleet-downsizing), [RESULTS E1](docs/RESULTS.md#e1--methods-compared-on-the-three-levels) |
| Exact | OR-Tools CP-SAT model (one vehicle, small instances) for the optimality gap | [§11](docs/ALGORITHMS.md#11-exact-cp-sat-model-and-optimality-gap), [RESULTS E6](docs/RESULTS.md#e6--optimality-gap-on-small-instances) |

```mermaid
flowchart LR
    I[Instance JSON / generator] --> F[Fleet selection]
    F --> P[Placement: Extreme Points]
    P -- parcels left over --> F
    M[Metaheuristic: BRKGA / SA] -- loading order --> P
    P --> V[Validator]
    V --> K[KPIs + objective]
    K --> O[Plan JSON / Plotly 3D / Streamlit / API]
```

## Results (measured)

Monetised objective Z, mean over 5 (easy, medium) or 3 (hard) synthetic instances per
level; BRKGA / SA with 150 evaluations; all plans valid and complete
([full results, figures and caveats](docs/RESULTS.md)):

| level (parcels) | first-fit baseline | Extreme Points (LIFO-aware) | BRKGA | SA |
|---|---|---|---|---|
| easy (34–60) | 3 606 | 2 082 | 1 692 | **1 514** |
| medium (123–150) | 8 934 | 4 574 | 4 155 | **4 043** |
| hard (217–241) | 18 480 | 11 116 | 9 727 | **9 609** |

![Objective by method and level](docs/img/results/main_objective.png)

- LIFO-aware placement cuts the baseline's objective by 40–49 %, mainly by avoiding
  rehandling; the metaheuristics cut a further 9–27 % by finding cheaper fleets and fewer
  rehandlings, at the cost of seconds (easy) to ~3.5 minutes (hard) of runtime.
- With unit weights instead of TL, an optimiser left 19 parcels behind on average to save
  a vehicle; the monetised objective prevents this
  ([E5](docs/RESULTS.md#e5--objective-design-simple-vs-monetised)).
- Few instances per level and tiny search budgets: differences between BRKGA and SA are
  within noise.

**Optimality gap.** On 6–8 parcel instances CP-SAT proves the single-vehicle optimum (19
of 20 instances could be settled: 15 optimal, 4 provably needing more than one vehicle).
Gaps are measured on a linear version of Z. When parcels fit easily, Extreme Points, BRKGA
and SA always pick the optimal vehicle and lose 1–6 % on centre of gravity. On *tight*
instances the greedy heuristic found the one-vehicle optimum in 1 of 6 cases, BRKGA in 4
and SA in 3 (100 evaluations) ([E6](docs/RESULTS.md#e6--optimality-gap-on-small-instances)).

Interactive 3D plans (download and open in a browser; colour = stop, thick black outline =
fragile, translucent dashed = soft): [hand-made example](docs/img/example_plan.html) ·
[demo run](docs/img/demo_plan.html) (`python run_demo.py --n 150 --html docs/img/demo_plan.html`).

## Data

Synthetic instances with three difficulty levels (easy / medium / hard – the hard level
has 150–300 parcels filling ~92 % of a light truck's volume) and a loader for the
Bischoff & Ratcliff (1995) container-loading benchmark (OR-Library thpack1–7, downloaded
on demand, not committed). On the benchmark – no weights, no soft parcels, one stop – the
Extreme Points core fills 73–80 % of one container (first 10 problems of each set). On
the synthetic data, the side constraints cost a lot of space: relaxing load limits, soft
parcels and the stop order raises one light truck's utilisation from 35 % to 73 %. See
[docs/DATA.md](docs/DATA.md).

## Installation

Requires Python 3.11+.

```bash
git clone https://github.com/ddogru/cargo-load-optimizer.git
cd cargo-load-optimizer
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,viz,exact,app,api]"
```

Extras: `viz` = Plotly 3D views and result figures, `exact` = OR-Tools CP-SAT,
`app` = Streamlit demo, `api` = FastAPI server, `dev` = tests and linting. The core
package needs only pydantic and numpy.

## Usage

```python
from cargo_loading import compute_kpis, evaluate, generate_level, validate
from cargo_loading.solver import solve

inst = generate_level("medium", seed=0)  # or schemas.load_instance("file.json")
sol = solve(inst, "extreme_points")  # or "first_fit", "brkga", "sa" (max_evals=150)

report = validate(inst, sol)  # independent hard-constraint check
kpis = compute_kpis(inst, sol)
print(report.is_valid, kpis.n_vehicles, kpis.rehandling)
print(evaluate(inst, kpis))  # cost / rehandling / CoG / unassigned in TL
sol.to_json("plan.json")
```

JSON Schemas for input and output: [docs/schemas/](docs/schemas/)
(regenerate with `python -m cargo_loading.schemas docs/schemas`).

**Command-line demo** (metaheuristics are opt-in because they take seconds to minutes):

```bash
python run_demo.py --level hard --seed 1
python run_demo.py --n 60 --methods extreme_points brkga sa --evals 200 --html plan.html
```

**Streamlit app** – generate or upload an instance, choose the algorithm, soft-parcel
strategy, support ratio and objective parameters, then inspect the validator verdict,
KPIs, objective breakdown, fleet and search logs and the 3D plan; download the plan:

```bash
streamlit run app/streamlit_app.py
```

**HTTP API** – one endpoint, `POST /optimize` (instance + options in, plan + verdict + KPIs
out); interactive docs at http://127.0.0.1:8000/docs:

```bash
uvicorn cargo_loading.api:app
```

```bash
curl -s -X POST localhost:8000/optimize -H 'Content-Type: application/json' \
  -d "{\"instance\": $(cat data/instances/easy_seed0.json), \"method\": \"extreme_points\"}"
```

**Experiments and checks:**

```bash
python scripts/run_experiments.py && python scripts/make_figures.py   # RESULTS E1–E5
python scripts/gap_experiment.py                                     # RESULTS E6
pytest
ruff check . && ruff format --check .
```

## Project layout

```
src/cargo_loading/   core package (no UI code)
  models.py          input data model (parcels, vehicles, instance)
  solution.py        output data model (placements per vehicle)
  schemas.py         pydantic schemas for files and API, JSON Schema export
  geometry.py        box overlap / contact helpers
  validator.py       independent hard-constraint checker
  kpi.py             KPIs incl. rehandling and centre-of-gravity deviation
  objective.py       objective function (monetised / simple), TOML config
  generator.py       seeded synthetic generator + difficulty levels
  benchmarks.py      Bischoff & Ratcliff (OR-Library thpack) loader
  packing/           single-vehicle placement: VehicleState (fast feasibility),
                     first-fit, Extreme Points, soft-parcel strategies
  fleet.py           minimum-cost fleet enumeration + feedback loop
  meta/              random-key decoder, BRKGA, simulated annealing, fleet downsizing
  exact.py           CP-SAT model for small instances, linear objective, gap
  solver.py          solve(instance, method) -> Solution
  viz.py             Plotly 3D load plan (optional dependency)
  api.py             FastAPI app with POST /optimize (optional dependency)
app/                 Streamlit demo app (UI only; calls the package)
run_demo.py          command-line demo
scripts/             experiments, figures, gap experiment, benchmark download, README example
configs/             objective parameters (default.toml) and experiment plan (experiments.toml)
results/             measured experiment outputs (CSV + Markdown tables)
data/instances/      example instances (easy / medium / hard, seed 0)
data/benchmarks/     benchmark notes; raw files are downloaded, not committed
docs/                problem definition, algorithms, results, data, glossary, JSON schemas
tests/               pytest suite (validator-based, incl. app and API tests)
.github/workflows/   CI: lint + format + tests on Python 3.11 and 3.12
```

## Dependencies

Each dependency was added only when a phase needed it, with the reason recorded here.

| Package | Scope | Why |
|---|---|---|
| pydantic | runtime | Validates JSON input/output at the system boundary with clear error messages and exports JSON Schema (API-first). Algorithms keep using plain dataclasses, so there is no validation overhead in inner loops. |
| numpy | runtime | Vectorised feasibility checks: all candidate positions of a parcel are tested against all placed boxes in one array operation, which makes the heuristics fast enough to be called thousands of times by the metaheuristics. |
| ortools | optional `[exact]` | Google's CP-SAT solver: free, strong on packing-type models with Boolean disjunctions, and proves optimality on small instances. Only the gap experiment needs it. |
| plotly | optional `[viz]`, `[app]` | Interactive 3D load plans that open in any browser. |
| matplotlib | optional `[viz]` | Static PNG result figures for the README and RESULTS.md. |
| streamlit | optional `[app]` | Turns a Python script into an interactive web app; keeps the demo separate from the core package. |
| fastapi, uvicorn | optional `[api]` | HTTP API whose request/response validation and OpenAPI docs come directly from the pydantic schemas; uvicorn serves it. |
| pytest, httpx | dev | Test runner; httpx is required by FastAPI's test client. |
| ruff | dev | One fast tool for linting, import sorting and formatting (replaces flake8 + isort + black). |
| hatchling | build | Minimal, standards-based build backend for the `src/` layout. |

## Assumptions and limits

- All parcels are rectangular boxes with known dimensions; edges are axis-parallel.
  Parcels are never tipped over; rotation means a 90° turn in the horizontal plane.
- A parcel above the floor needs ≥ 80 % of its base supported (configurable); weight is
  propagated down through contact faces in proportion to contact area.
- Rehandling cost (20 TL per move), the CoG penalty and the fleet values are
  **assumptions**, not measured operator data. All parcel data is synthetic or from a
  public benchmark ([docs/DATA.md](docs/DATA.md)).
- The exact model covers one vehicle and 6–8 parcels; on larger instances the distance to
  the optimum is unknown.
- Experiments use few instances per setting and small search budgets
  ([limitations](docs/RESULTS.md#limitations-of-these-results)).

## Roadmap

- [x] Phase 0 — project skeleton: packaging, CI, tests, docs structure
- [x] Phase 1 — data model, JSON schemas, validator, KPIs, objective config
- [x] Phase 2 — placement: baseline first-fit + LIFO-aware Extreme Points
- [x] Phase 3 — fleet selection with feedback loop; soft-parcel strategies
- [x] Phase 4 — metaheuristics (BRKGA, simulated annealing)
- [x] Phase 5 — exact CP-SAT model and optimality gap
- [x] Phase 6 — difficulty levels and Bischoff & Ratcliff benchmark loader
- [x] Phase 7 — reproducible experiments, results tables and plots
- [x] Phase 8 — Plotly 3D view and Streamlit demo
- [x] Phase 9 — FastAPI `/optimize` endpoint, final documentation review

**Future work (out of scope):** route generation, time windows, axle-load limits,
incompatible cargo types, irregularly shaped parcels, vertical (tipping) rotations,
multi-vehicle exact models, larger search budgets and more seeds per experiment.

## License

[MIT](LICENSE)
