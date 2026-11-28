# Results

Every number here comes from a script in this repository and can be reproduced with the
stated seeds and budgets. Metaheuristic budgets are counted in decoder calls, so only the
measured *times* depend on the machine (an 8-core arm64 laptop, Python 3.12).

```bash
python scripts/run_experiments.py        # E1–E5 -> results/experiments/*.csv (~10 min, 6 workers)
python scripts/make_figures.py           # -> docs/img/results/*.png
python scripts/gap_experiment.py         # E6 -> results/gap.csv
python scripts/download_benchmarks.py --evaluate 10   # E7, see docs/DATA.md
```

Parameters: [`configs/experiments.toml`](../configs/experiments.toml). Instances: the
difficulty levels of [DATA.md](DATA.md) (load model "weight"). Objective: the monetised
Z of [PROBLEM_DEFINITION.md §7](PROBLEM_DEFINITION.md) (trip cost + 20 TL per rehandling
+ 150 TL × CoG deviation + γ per parcel left behind). **All 256 plans of E1–E5 passed the
independent validator**, and none left a parcel behind except in E5's "simple" variant.

## E1 – Methods compared on the three levels

5 seeds for easy and medium, 3 for hard; BRKGA and SA with 150 evaluations
([`main.csv`](../results/experiments/main.csv)). Means per level:

| level | method | Z (TL) | trip cost (TL) | vehicles | rehandling | CoG D | time (s) |
|---|---|---|---|---|---|---|---|
| easy | first_fit | 3 606 | 3 000 | 1.4 | 27.8 | 0.33 | 0.0 |
| easy | extreme_points | 2 082 | 2 040 | 1.0 | 0.0 | 0.28 | 0.1 |
| easy | brkga | 1 692 | 1 680 | 1.0 | 0.0 | 0.08 | 3.7 |
| easy | sa | **1 514** | 1 500 | 1.0 | 0.0 | 0.09 | 4.2 |
| medium | first_fit | 8 934 | 4 380 | 1.6 | 226.6 | 0.15 | 0.7 |
| medium | extreme_points | 4 574 | 3 960 | 1.8 | 29.8 | 0.12 | 0.8 |
| medium | brkga | 4 155 | 3 900 | 2.0 | 12.0 | 0.10 | 55.7 |
| medium | sa | **4 043** | 3 900 | 2.0 | 6.4 | 0.10 | 59.3 |
| hard | first_fit | 18 480 | 7 600 | 2.7 | 543.3 | 0.09 | 2.6 |
| hard | extreme_points | 11 116 | 7 600 | 2.7 | 175.0 | 0.11 | 3.8 |
| hard | brkga | 9 727 | 7 600 | 2.7 | 105.7 | 0.09 | 216.4 |
| hard | sa | **9 609** | 7 600 | 2.7 | 99.7 | 0.11 | 224.7 |

![E1 objective](img/results/main_objective.png)
![E1 rehandling and vehicles](img/results/main_rehandling_vehicles.png)

**Reading.**
- *LIFO awareness is the largest single gain:* Extreme Points cuts the random first-fit
  baseline's objective by 42 % (easy), 49 % (medium) and 40 % (hard), mostly through
  rehandling (543 → 175 moves on hard).
- *The metaheuristics improve every level further:* −19 % / −27 % (BRKGA / SA) on easy,
  −9 % / −12 % on medium, −12.5 % / −14 % on hard versus Extreme Points. On easy the gain is
  a cheaper vehicle (panel van instead of light truck, fleet downsizing); on medium a
  cheaper fleet mix (more but smaller vehicles: 2.0 vs 1.8, 3 900 vs 3 960 TL) plus fewer
  rehandlings; on hard the fleet stays the same and the gain is rehandling (175 → ~100).
- SA was best on average on all three levels, but not on every instance (BRKGA won 5 of
  13 instances). With this budget the difference between the two is small compared with
  the difference to the greedy heuristic.
- *Cost:* the metaheuristics need ~4 s (easy), ~1 min (medium) and ~4 min (hard) for
  150 evaluations, versus under 4 s for the heuristic.
- Hard instances still need 175 → 100 rehandlings even after search: with 8 stops and
  ~220 parcels in 2–3 vehicles, perfect LIFO is often geometrically impossible at this
  fleet cost, and the objective prices a rehandling (20 TL) far below a vehicle.

## E2 – Convergence

Medium level, seeds 0–1, 300 evaluations (180 on the first fleet, the rest on downsizing
attempts) ([`convergence.csv`](../results/experiments/convergence.csv)).

![E2 convergence](img/results/convergence.png)

SA improves in large early steps (on seed 1 it reaches its final value after 2
evaluations); BRKGA improves more gradually, generation by generation. Neither curve is
flat at the end on seed 0, so a larger budget would likely still help.

## E3 – Sensitivity (Extreme Points, medium level, 5 seeds)

One parameter varied at a time ([`sensitivity.csv`](../results/experiments/sensitivity.csv)):

| parameter | values | volume utilisation | trip cost (TL) |
|---|---|---|---|
| fragile share | 0 → 40 % | 32.6 % → 20.2 % | 3 900 → 5 400 |
| soft share | 0 → 30 % | 31.6 % → 24.5 % | 3 960 → 4 740 |
| min. support ratio | 60 → 100 % | 32.6 % → 23.8 % | 3 900 → 4 740 |
| load model | weight → area | 30.9 % → 33.2 % | 3 960 → 3 900 |

![E3 sensitivity](img/results/sensitivity.png)

More fragile or soft parcels and a stricter support rule all reduce what fits into a
vehicle and raise the cost; the effect is small up to ~10–20 % and grows beyond. Trip
cost moves in steps because vehicles are discrete. Rehandling does not move
monotonically (e.g. 21.8 → 0.2 over the fragile range) because a fleet change reshuffles
which stops share a vehicle – single-seed noise is large here, so only the utilisation
and cost trends should be read from this experiment.

## E4 – Soft-parcel strategies (Extreme Points, medium level, 5 seeds)

([`soft.csv`](../results/experiments/soft.csv))

| soft share | strategy | Z (TL) | trip cost (TL) | rehandling |
|---|---|---|---|---|
| 10 % | (A) individual | 4 574 | 3 960 | 29.8 |
| 10 % | (B) reserved zone | 4 696 | 3 900 | 39.0 |
| 10 % | (C) virtual box | **4 255** | 4 140 | 4.6 |
| 20 % | (A) individual | **4 781** | 4 380 | 19.0 |
| 20 % | (B) reserved zone | 5 072 | 4 380 | 33.4 |
| 20 % | (C) virtual box | 5 230 | 5 040 | 8.4 |
| 30 % | (A) individual | **5 049** | 4 740 | 14.8 |
| 30 % | (B) reserved zone | 5 913 | 4 680 | 60.4 |
| 30 % | (C) virtual box | 5 975 | 5 340 | 30.8 |

![E4 soft strategies](img/results/soft_strategies.png)

(C) always gives the fewest rehandlings and wins at 10 % soft parcels; from 20 % on, its
partly empty enclosing boxes cost vehicles and the simple strategy (A) wins. (B) never
wins: the reserved top layer is wasted wherever box stacks do not reach it, and bags of
later stops end up on top of earlier stops' boxes. This confirms the smaller Phase 3
comparison (ALGORITHMS.md §7) on a larger sample.

## E5 – Objective design: simple vs monetised

BRKGA (100 evaluations) on 5 medium instances, minimising either the simple weighted sum
with unit weights or the monetised objective; both plans then scored on all KPIs
([`objective.csv`](../results/experiments/objective.csv)):

| objective minimised | trip cost (TL) | parcels left behind | rehandling | CoG D | monetised Z (TL) |
|---|---|---|---|---|---|
| simple (unit weights) | 2 520 | **19.2** | 27.6 | 0.07 | 83 723 |
| monetised | 3 900 | 0 | 13.4 | 0.12 | 4 186 |

![E5 objective design](img/results/objective_design.png)

With unit weights a parcel left behind "costs" 1 against a vehicle costing thousands, so
the search drops on average 19 parcels to save a vehicle – the plan looks cheap and is
useless. This is the measured reason for the monetised design: every term is in TL, and
leaving a parcel costs at least as much as another trip.

## E6 – Optimality gap on small instances

Command: `python scripts/gap_experiment.py --sizes 6 8 --seeds 0 1 2 3 4 --limit 60`
([`gap.csv`](../results/gap.csv)). Gap = (Z_lin − Z_opt) / Z_opt with the linear objective
of [ALGORITHMS.md §11](ALGORITHMS.md#11-exact-cp-sat-model-and-optimality-gap); BRKGA and SA
with 100 evaluations.

| family | instances (optimal) | method | mean gap | max gap | gap = 0 | mean time (s) |
|---|---|---|---|---|---|---|
| roomy | 10 (10) | CP-SAT | 0 | 0 | – | 0.59 |
| roomy | 10 (10) | first_fit | 22.2% | 166.0% | 0/10 | 0.00 |
| roomy | 10 (10) | extreme_points | 5.0% | 6.2% | 0/10 | 0.00 |
| roomy | 10 (10) | brkga | 3.6% | 5.5% | 0/10 | 0.11 |
| roomy | 10 (10) | sa | 3.7% | 4.9% | 0/10 | 0.12 |
| tight | 10 (6) | CP-SAT | 0 | 0 | – | 0.07 |
| tight | 10 (6) | first_fit | 106.0% | 112.0% | 0/6 | 0.00 |
| tight | 10 (6) | extreme_points | 84.0% | 102.8% | 0/6 | 0.00 |
| tight | 10 (6) | brkga | 34.4% | 100.8% | 0/6 | 0.11 |
| tight | 10 (6) | sa | 49.8% | 100.8% | 0/6 | 0.12 |

On roomy instances every method finds the right vehicle and loses 3–6 % on centre of
gravity only. On tight instances the greedy heuristic needs a second vehicle in 5 of 6
cases where one is provably enough; BRKGA / SA recover the single vehicle in 3 / 2 of
them. The analysis led to the decoder's stop-mixing gene (ALGORITHMS.md §11).

## E7 – Literature benchmark (Bischoff & Ratcliff 1995)

First 10 problems of BR1–BR7, Extreme Points, one container, all plans valid: mean volume
utilisation 72.8–80.3 % per set (details and caveats in [DATA.md §3](DATA.md)).

## Limitations of these results

- Synthetic data with illustrative parameters (fleet costs, α = 20 TL, β); no real
  operator data.
- Few seeds per cell (3–5): differences of a few percent between BRKGA and SA are within
  the seed-to-seed spread and should not be over-interpreted.
- Small budgets (100–300 evaluations); the convergence curves show the searches had not
  fully converged.
- The gap is known only for 6–8 parcels and one vehicle.
