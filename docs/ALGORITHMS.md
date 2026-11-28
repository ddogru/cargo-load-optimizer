# Algorithms

Each component is described with the same structure: idea, step-by-step procedure, why it
was chosen, complexity, limitations. Terms are explained in [GLOSSARY.md](GLOSSARY.md);
the exact rules are in [PROBLEM_DEFINITION.md](PROBLEM_DEFINITION.md).

Contents

1. [Validator](#1-validator-reference-checker) – implemented (Phase 1)
2. [KPIs: rehandling and CoG](#2-kpis-rehandling-and-cog) – implemented (Phase 1)
3. [Objective function](#3-objective-function) – implemented (Phase 1)
4. Baseline: first-fit placement – Phase 2
5. LIFO-aware Extreme Points heuristic – Phase 2
6. Fleet selection and repack/upgrade feedback loop – Phase 3
7. Soft-parcel strategies: (C) virtual enclosing box, (B) reserved zone – Phase 3
8. Biased random-key genetic algorithm (BRKGA) – Phase 4
9. Simulated annealing – Phase 4
10. Exact CP-SAT model for small instances – Phase 5

---

## 1. Validator (reference checker)

`cargo_loading.validator.validate(instance, solution) -> ValidationReport`

**Idea.** One small, readable module that decides whether a plan is valid. It is not an
optimiser and shares no code with the algorithms except the tiny geometry helpers. Every
algorithm test asks the validator, so a bug in a heuristic cannot hide behind a matching
bug in its own checks.

**Steps.**

1. *Bookkeeping:* every parcel of the instance appears exactly once (placed or listed as
   unassigned); vehicle types exist; fleet limits (`available`) hold; vehicle uids unique.
2. Per vehicle, per parcel: placed dimensions match the parcel and its rotation; rotation
   only if `can_rotate`; the box lies inside the vehicle.
3. Every pair of parcels: no shared volume (touching faces are fine).
4. Total weight ≤ payload.
5. Contacts: for each parcel above the floor, find the parcels whose top face is at its
   base height and the footprint overlap with each → supported share of the base area
   (≥ 80 % by default) and "rests on a soft parcel" check.
6. Load on top: sort parcels from the top down; each passes its own weight plus what it
   received to its supporters, split by contact area. The received load is compared to
   `max_load_on_top`.

The report lists *all* violations (code, message, vehicle, parcels) instead of stopping at
the first one, and also returns the computed load on top and support share of every
parcel, which shows how close a plan is to its limits.

**Why this design.** Clarity over speed: an O(n²) pairwise check is trivially correct and
fast enough (300 parcels ≈ 45 000 pairs, a few hundredths of a second in Python).
Area-proportional load transfer is a standard simplification of how weight flows through
a stack; the alternative "all weight above the footprint" is simpler but rejects
physically fine plans (it charges a box for weight that a neighbouring stack carries).

**Complexity.** O(n²) per vehicle for overlap and contact detection, O(n log n + m) for
the load propagation (m = number of contacts).

**Limitations.** Load transfer assumes rigid boxes and ignores friction, tipping and
dynamic forces during driving. Support is purely area-based (the 80 % rule); it does not
check whether the supported area surrounds the box's centre of gravity.

## 2. KPIs: rehandling and CoG

`cargo_loading.kpi.compute_kpis(instance, solution) -> KPIReport`

**Rehandling.** For each stop `s` in order, start from the parcels unloaded at `s` and
collect every later-stop parcel that blocks one of them – either lying on top of it or
standing between it and the door (overlapping `y–z` projection, larger `x`). Repeat for
the newly collected parcels until nothing is added (a blocker can itself be blocked). The
number of collected parcels is the rehandling count of that stop; the total is summed
over stops and vehicles.
*Why count parcels, not pairs:* the cost of rehandling is the work of moving a parcel; a
parcel that blocks three others is still moved once per stop.
*Complexity:* O(S · n²) per vehicle in the worst case (S = number of stops).

**CoG deviation.** Weight-averaged box centre compared with the floor centre, normalised
by the half-length and half-width of the vehicle so that `D ∈ [0, 1]` for every vehicle
size. Aggregated over vehicles weighted by load weight (a light van being off-centre
matters less than a full truck). CoG height is reported but not penalised.

**Other KPIs.** Volume and weight utilisation over the *used* vehicles, number of
vehicles, total trip cost, unassigned parcels, runtime.

## 3. Objective function

`cargo_loading.objective.evaluate(instance, kpis, config) -> ObjectiveBreakdown`

```
Z = Σ trip cost + α · rehandling + β · D + γ · unassigned        (all in TL)
α = minutes_per_rehandling × labour_cost_per_minute     default 2 × 10 = 20 TL
β = cog_penalty_ratio × cheapest vehicle cost           default 0.10 × 1500 = 150 TL
γ = unassigned_penalty_ratio × most expensive cost      default 1.0 × 4200 = 4200 TL
```

Parameters live in [`configs/default.toml`](../configs/default.toml).

**Why monetised.** The raw terms have different units and scales (thousands of TL vs.
single-digit counts vs. a number in [0, 1]), so unit weights are meaningless and would
need re-tuning for every instance. Expressing each term in TL gives every weight a
real-world interpretation that can be argued with and changed. Scaling β and γ to the
fleet's own costs keeps them sensible if the fleet changes. γ ≥ the most expensive trip
means the optimiser never "saves money" by leaving a parcel behind.

**Alternatives considered.**
*Lexicographic* (first minimise cost, then rehandling, then CoG): simple, but forbids any
trade-off – e.g. it would accept 30 rehandlings to save 1 TL.
*Simple weighted sum* of raw values: kept as the `simple` mode and compared in Phase 7.

**Limitations.** α and β are assumptions, not measured operator data; the sensitivity
analysis in Phase 7 shows how results change when they vary.
