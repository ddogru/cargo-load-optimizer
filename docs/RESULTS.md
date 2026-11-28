# Results

Every number here comes from a script in this repository that can be re-run with the
stated seeds. The full experiment suite (many instances, budgets, sensitivity analysis,
plots) is Phase 7; until then this file collects the measured results per phase.

## Optimality gap on small instances (Phase 5)

Command: `python scripts/gap_experiment.py --sizes 6 8 --seeds 0 1 2 3 4 --limit 60`
(raw data: [`results/gap.csv`](../results/gap.csv)). Gap = (Z_lin − Z_opt) / Z_opt with
the linear objective of [ALGORITHMS.md §11](ALGORITHMS.md#11-exact-cp-sat-model-and-optimality-gap);
BRKGA and SA with 100 evaluations.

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

Earlier per-phase measurements (small samples) are in ALGORITHMS.md §6, §7 and §10.
