# Algorithms

Each component is described with the same structure: idea, step-by-step procedure, why it
was chosen, complexity, limitations. Terms are explained in [GLOSSARY.md](GLOSSARY.md);
the exact rules are in [PROBLEM_DEFINITION.md](PROBLEM_DEFINITION.md).

Contents

1. [Validator](#1-validator-reference-checker) – implemented (Phase 1)
2. [KPIs: rehandling and CoG](#2-kpis-rehandling-and-cog) – implemented (Phase 1)
3. [Objective function](#3-objective-function) – implemented (Phase 1)
4. [Baseline: first-fit placement](#4-baseline-first-fit-placement) – implemented (Phase 2)
5. [LIFO-aware Extreme Points heuristic](#5-lifo-aware-extreme-points-heuristic) – implemented (Phase 2)
6. [Fleet selection and repack/upgrade feedback loop](#6-fleet-selection-and-feedback-loop) – implemented (Phase 3)
7. [Soft-parcel strategies](#7-soft-parcel-strategies) – implemented (Phase 3)
8. [Metaheuristics: shared decoder and fleet downsizing](#8-metaheuristics-shared-decoder-and-fleet-downsizing) – implemented (Phase 4)
9. [Biased random-key genetic algorithm (BRKGA)](#9-biased-random-key-genetic-algorithm-brkga) – implemented (Phase 4)
10. [Simulated annealing (SA)](#10-simulated-annealing-sa) – implemented (Phase 4)
11. [Exact CP-SAT model and optimality gap](#11-exact-cp-sat-model-and-optimality-gap) – implemented (Phase 5)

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
*Simple weighted sum* of raw values: kept as the `simple` mode and compared in
[RESULTS E5](RESULTS.md#e5--objective-design-simple-vs-monetised).

**Limitations.** α and β are assumptions, not measured operator data.
[RESULTS E3b](RESULTS.md#e3b--price-of-a-rehandling-α) measures how the plans change when α
varies; β was not varied.

## Shared building block: incremental feasibility state

`cargo_loading.packing.VehicleState` answers "can this parcel go here?" for one vehicle
while it is being filled. It enforces the same hard constraints as the validator, but:

- **vectorised:** all candidate positions of a parcel are checked against all placed boxes
  in one numpy operation (an E × n matrix of overlaps and contact areas);
- **incremental:** the weight resting on each box is stored, and placing a parcel only
  pushes its own weight down the support graph (the load model is linear, so adding
  weight never changes how earlier weight was split).

One extra rule keeps the bookkeeping exact: a parcel may not be slid *under* an already
placed box so that its top touches that box (that would change the supporters of a box
that is already placed). This forbids only rare positions.

The validator is not built on this class, on purpose – it stays the independent judge.
During development it caught exactly this "slid under" case (3 load-on-top and 1
soft-parcel violations in 30 test runs – a development check, not a script in
`results/`) before the rule above was added.

## 4. Baseline: first-fit placement

`pack_first_fit(vehicle, cargos)`; `solve(instance, "first_fit", seed=...)`

**Idea.** The simplest reasonable packer, used as a yardstick: no knowledge of stops,
no scoring.

**Steps.**
1. Shuffle the parcels with the given seed (random order).
2. Candidate points start at the cab-left-floor corner `(0, 0, 0)`; every placed box adds
   its three outer corners `(x+l, y, z)`, `(x, y+w, z)`, `(x, y, z+h)`.
3. For each parcel, try both orientations at all candidate points and take the first
   feasible one in order of smallest `x`, then `z`, then `y` (deep, low, left).
4. Parcels that fit nowhere go to the next vehicle.

**Why.** A first-fit rule is the standard lower bar in the packing literature; any
"smart" method must beat it to be worth its complexity.

**Complexity.** O(n · E · n) per vehicle with E ≤ 3n candidate points, vectorised.

**Limitations.** Unaware of LIFO, so rehandling is high; corner points without
projection leave gaps.

## 5. LIFO-aware Extreme Points heuristic

`pack_extreme_points(vehicle, cargos)`; `solve(instance, "extreme_points")`

**Idea.** *Extreme Points* (Crainic, Perboli & Tadei, 2008): after a box is placed, the
interesting positions for the next boxes are its outer corners **projected** back onto
the nearest box or wall (e.g. the corner on top of a box is slid back towards the cab
until it touches something). Combined with a loading order and a scoring rule that
respect the delivery sequence.

**Steps.**
1. *Loading order* (`lifo_order`): last stop first (it belongs deepest, at the cab);
   within a stop rigid before soft (soft parcels must end on top), robust before
   fragile, then larger base area and taller first.
2. Start with the single extreme point `(0, 0, 0)`.
3. For the next parcel, check every extreme point × allowed orientation for feasibility
   (vectorised) and score the feasible ones lexicographically:
   1. number of **blocking relations** the parcel would create with already placed boxes
      (same rule as the rehandling KPI, direct relations only),
   2. `x + length` – build compact "walls" from the cab towards the door, so each stop
      forms a slab and the door side stays free for earlier stops,
   3. `z` – lower is more stable and lowers the centre of gravity,
   4. `y` – deterministic tie-break.
4. Place the parcel at the best point whose load-on-top check also passes, remove that
   point, add the 3 new corners and their 6 projections.
5. Parcels that fit nowhere go to the next vehicle.

**Why this method.** EP is a well-studied constructive heuristic for 3D packing that is
both fast and dense, and it is the usual *decoder* inside metaheuristics (§8–10 search
over the order and orientations and let EP build the plan). Putting the
blocking count first in the score turns LIFO from an afterthought into the main goal.

**Complexity.** Up to ~9 new points per placed box, so E = O(n); each parcel costs
O(E · n) vectorised work, O(n² · E) = O(n³) elementary operations per vehicle in the
worst case. Measured per packing pass (one vehicle type, `run_demo.py --vehicle V1`):
150 parcels ≈ 0.2–0.3 s, 250 parcels ≈ 2 s on a laptop. A full `solve` with fleet
selection runs several passes (≈ 1 s at 150 parcels, ≈ 4 s on the hard level).

**Limitations.**
- Greedy: a decision is never revisited, so the result depends strongly on the order.
- The blocking score counts direct relations only; transitive blocking is measured by the
  KPI afterwards.
- When the only feasible spot blocks an earlier-stop parcel, it is still taken (a
  rehandling costs 20 TL, a new vehicle 1500 TL or more).
- Vehicles are filled one after another, so each vehicle receives a contiguous range of
  stops (the first vehicle the last stops); fleet choice is §6.

## 6. Fleet selection and feedback loop

`cargo_loading.fleet.select_fleet_and_pack`; used by `solve(instance)` when no
`vehicle_id` is given.

**Idea.** First decide *how many vehicles of which type* with a cheap capacity argument,
then check the choice by actually packing, and learn from failures.

**Steps.**
1. *Demand:* total volume `V` and weight `W` of the parcels that fit at least one vehicle
   type alone (others are reported unassigned).
2. *Fleet enumeration* (`cheapest_fleets`): list every fleet (count per type, respecting
   `available`) with `fill · volume ≥ V` and `payload ≥ W`, sorted by cost, then by
   number of vehicles. `fill` is the volume utilisation we assume the packer can reach.
   A small depth-first search is exact here: real fleets have a handful of types and
   each type's count is bounded by what it alone would need.
3. *Feasibility cut:* skip fleets in which some parcel fits no vehicle type (e.g. a long
   parcel and vans only) – they cannot succeed whatever the packer does.
4. Start with `fill = 1.0` (the pure lower bound), take the cheapest untried fleet, pack its
   vehicles largest first with the placement heuristic.
5. Everything loaded → done. Otherwise set `fill` to what was actually achieved
   (`loaded volume / fleet volume`, at most `0.9 × fill` to guarantee progress) and go to 4.
6. Stop after 15 attempts or when no fleet is left; return the attempt that loaded most.

Every attempt is logged (`Solution.meta["fleet_log"]`); `run_demo.py` prints it, e.g.
(150 parcels, seed 42):

```
fleet try 1: fill=1.00 {'V2': 1} cost=2400 loaded=50% retry
fleet try 2: fill=0.33 {'V3': 1} cost=4200 loaded=95% retry
fleet try 3: fill=0.29 {'V1': 1, 'V3': 1} cost=5700 loaded=100% OK
```

**Why.** Starting optimistic means the loop can never skip a cheaper fleet that would have
worked; the measured fill makes the next guess realistic after one failure, so it
converges in a few attempts (2.2 on average for Extreme Points over 30 generated
instances with 60–150 parcels). On those 30 instances the selected fleet was never more
expensive than "largest vehicle type only", and strictly cheaper on 28 (development
check with `generate_instance(n, seed)` for n ∈ {60, 100, 150}, seeds 0–9; not a script
in `results/`).

**Alternatives considered.**
- *Integer program* for the fleet: solves the same enumeration, but needs a solver for
  ≤ ~6 integer variables and does not return the ranked list the loop needs.
- *Greedy cheapest per m³:* not exact – two vans can be cheaper than one truck.
- *Try each single type:* never considers mixed fleets.

**Complexity.** Enumeration ≤ Π(bound_t + 1) nodes (a few thousand at most); each attempt
costs one packing run, so the loop costs a few packing runs.

**Limitations.**
- Not guaranteed to be optimal: lowering `fill` removes fleets from the list, and a mixed
  fleet that fails might have worked with another split of the parcels.
- Volume utilisation is a coarse predictor. In the example above the 34.6 m³ truck
  took only ~10.4 m³ (30 %): with the generator's `max_load_on_top` values, stacks rarely
  get much higher than the van's 170 cm, so the truck's extra height is mostly unused.
  Taller vehicles therefore look "emptier" than they are useful.

## 7. Soft-parcel strategies

`pack_extreme_points(..., soft_strategy=...)`, `solve(..., soft_strategy=...)`,
module `cargo_loading.packing.soft`.

Soft parcels (bags, sacks) may carry nothing, so wherever one lies, the space above it is
lost. Three strategies:

- **(A) individual** (default): a bag is a box with "nothing on top"; the loading order
  puts bags after the rigid boxes of the same stop, so they tend to end on top.
- **(B) reserved zone:** rigid boxes may only use the height `H − h_zone`
  (`h_zone` = tallest bag, at most `H/2`); then bags are loaded into the free top layer;
  rigid boxes that did not fit below the zone get a second chance in the full height.
- **(C) virtual enclosing box:** bags of the same stop are put side by side in rows of at
  most one third of the vehicle width; each row's bounding box is placed like one parcel
  that needs a **fully** supported base (so every bag inside is fully supported), then
  replaced by the real bags. The load of each bag is pushed down individually, so the
  load-on-top rule stays exact.

**Measured comparison** (Phase 3; `generate_instance(150, 5, soft_ratio=0.3, seed=s)` for
s = 0–7, `solve(inst, "extreme_points", soft_strategy=...)` with fleet selection;
averages per instance; all 24 plans valid and complete):

| strategy | trip cost (TL) | rehandling | objective Z (TL) | time (s) |
|---|---|---|---|---|
| (A) individual | 5 063 | 13.6 | 5 351 | 1.1 |
| (B) reserved zone | 5 513 | 51.2 | 6 568 | 1.7 |
| (C) virtual box | 5 925 | 11.2 | 6 167 | 0.9 |

**Reading.** On this data the simple strategy (A) is cheapest. (B) wastes the reserved
layer wherever stacks do not reach it and puts bags of later stops on top of earlier
stops' boxes (more rehandling). (C) gives the fewest rehandlings, but its rows need a
fully supported footprint and contain empty space, so it needs more vehicles. The
row width of one third was picked in a quick check (fewer vans than full or half width).
This is a small experiment on synthetic data; [RESULTS E4](RESULTS.md#e4--soft-parcel-strategies-extreme-points-medium-level-5-seeds)
repeats it on the medium level at three soft shares, with partly different conclusions
(see there).

## 8. Metaheuristics: shared decoder and fleet downsizing

`cargo_loading.meta.decoder`, `cargo_loading.meta.search`; `solve(instance, "brkga" | "sa",
max_evals=300)`.

**Why a metaheuristic at all.** The Extreme Points heuristic is greedy: the loading order
is fixed by a sorting rule and a placement is never revisited. A different order within
a stop, or a different orientation, often packs tighter, balances the load better or
frees a whole vehicle. A **metaheuristic** searches over those choices and uses the
heuristic as a *decoder* that turns each choice into a full, valid plan.

**Representation (random keys).** Two numbers in [0, 1) per parcel, plus one global gene:
- *order key* – parcels are loaded in order of (stop descending, key); the stop part keeps
  the LIFO structure, the key only reorders parcels **within** a stop;
- *orientation key* – < 1/3: let the merit function choose; < 2/3: prefer unrotated;
  otherwise prefer rotated (falls back if the preferred orientation fits nowhere);
- *stop-mixing gene* g (added in Phase 5, see §11) – parcels are sorted by
  `−stop + μ·key` with `μ = num_stops · g²`: g = 0 keeps the strict stop order, larger g
  lets a parcel be loaded ahead of other stops when that packs better.

Any vector decodes to a plan that satisfies every hard constraint (the packer enforces
them), so the search never needs a repair step. The decoder packs a **fixed list of
vehicles** largest first; empty vehicles cost nothing and leftover parcels cost γ each,
so the monetised objective Z directly rewards freeing a vehicle and punishes incomplete
plans.

A special vector, `heuristic_keys`, reproduces the greedy heuristic exactly (tested).
Both metaheuristics start from it, so on the same fleet and under the same objective they
can never end worse than the heuristic.

**Fleet downsizing (`improve`).**
1. Greedy start: Extreme Points + fleet feedback loop → plan and fleet F0.
2. 60 % of the evaluation budget: search on F0.
3. The rest: search on up to two cheaper fleets – the most expensive ones still cheaper
   than F0 that pass the volume/weight bound and the shape cut. The greedy packer failed
   on them; a better order sometimes succeeds.
4. Return the lowest Z over all fleets; every attempt is in `meta["search_log"]`.

**Budget.** Counted in decoder calls (`max_evals`), not seconds, so a result depends only on
the seed and the budget, never on the machine. A decode costs ≈ 10 ms at 40 parcels,
≈ 0.3–0.4 s at 120–150 parcels and ≈ 1.4 s on the hard level (217–241 parcels), so 150
evaluations take seconds (easy), about a minute (medium) and about four minutes (hard).

## 9. Biased random-key genetic algorithm (BRKGA)

`cargo_loading.meta.brkga.brkga` (Gonçalves & Resende 2011, 2013).

**Steps (one generation).**
1. Sort the population (30 key vectors) by Z.
2. *Elite* (best 20 %) is copied unchanged – the best plan can never be lost.
3. *Mutants* (15 %) are brand-new random vectors – keeps diversity.
4. *Offspring* (the rest): one parent from the elite, one from the others; each gene comes
   from the elite parent with probability ρ = 0.7 (the "bias").

The first population contains the heuristic's vector plus random ones.

**Why.** Standard wrapper around Extreme-Points-style decoders for 3D packing; few
parameters with well-tested defaults; crossover of random keys never produces infeasible
children.

**Complexity.** One decode per new individual: (pop − elite) decodes per generation,
i.e. `max_evals` decodes in total.

**Limitations.** The budgets used here are tiny for a GA. The first population alone costs
30 decodes, then 24 per generation. With 150 evaluations, 90 go to the first fleet
(≈ 2.5 generations) and each downsizing fleet gets 30 – only its initial population, no
crossover at all. The GA is therefore far from converged; random mutants are mostly much
worse than the elite (the useful work is done by crossover with the elite).

## 10. Simulated annealing (SA)

`cargo_loading.meta.sa.simulated_annealing` (Kirkpatrick, Gelatt & Vecchi 1983).

**Steps.**
1. Start from the heuristic's vector.
2. Change it slightly (*neighbourhood move*): swap the order keys of two parcels **of the
   same stop** (35 %), give one parcel a new order key (30 %), re-draw the orientation key
   of a parcel that can actually rotate and is not square (25 %), or re-draw the
   stop-mixing gene g (10 %, see §8). Moves that cannot change anything (rotating a square
   box) are never generated.
3. Decode; accept an improvement always, a worsening of Δ TL with probability exp(−Δ/T)
   (Metropolis rule).
4. Temperature: T₀ is calibrated from 20 sample moves so that an average worsening is
   accepted with probability 0.5 at the start; T shrinks geometrically every evaluation
   and reaches 0.1 % of T₀ exactly when the budget is used up.
5. Return the best plan ever seen.

**Why next to BRKGA.** Same decoder, so directly comparable: BRKGA explores with a
population, SA spends every evaluation on a neighbour of a good plan – often the better
use of a small budget.

**Limitations.** One trajectory: a run can stay in one region of the search space; the
result depends on the seed. The 20 calibration decodes are part of the budget, so with 90
evaluations on the first fleet only ~70 are actual annealing moves.

### Measured comparison (Phase 4, historical)

Measured **before** the Phase 5 decoder change (stop-mixing gene, SA's fourth move), so the
current code gives slightly different numbers; the up-to-date comparison is
[RESULTS E1](RESULTS.md#e1--methods-compared-on-the-three-levels). 6 instances from
`generate_instance(n, seed=<seed column>)` (5 stops), 200 evaluations, algorithm seed 0;
every plan valid and complete. Z in TL (lower is better), time in seconds:

| parcels | seed | EP: Z / veh / rehand. / D | BRKGA: Z / veh / rehand. / D | SA: Z / veh / rehand. / D | time EP / GA / SA |
|---|---|---|---|---|---|
| 40 | 1 | 1 539 / 1 / 0 / 0.26 | **1 504** / 1 / 0 / 0.03 | 1 512 / 1 / 0 / 0.08 | 0.0 / 2.4 / 2.4 |
| 40 | 2 | 2 464 / 1 / 0 / 0.43 | **1 514** / 1 / 0 / 0.09 | 1 537 / 1 / 0 / 0.25 | 0.0 / 2.4 / 2.7 |
| 80 | 3 | 3 924 / 2 / 0 / 0.16 | 3 914 / 2 / 0 / 0.10 | **3 913** / 2 / 0 / 0.09 | 0.1 / 12.4 / 14.8 |
| 80 | 4 | 2 427 / 1 / 0 / 0.18 | **2 411** / 1 / 0 / 0.07 | 2 415 / 1 / 0 / 0.10 | 0.1 / 11.4 / 13.1 |
| 120 | 5 | 4 266 / 2 / 18 / 0.04 | 3 987 / 2 / 4 / 0.05 | **3 913** / 2 / 0 / 0.09 | 0.4 / 32.8 / 34.5 |
| 120 | 6 | 3 921 / 2 / 0 / 0.14 | 3 914 / 2 / 0 / 0.09 | **3 678** / 2 / 33 / 0.12 | 0.4 / 37.1 / 42.5 |

**Reading.**
- Both metaheuristics improved on the greedy plan on all six instances; neither is
  better everywhere (BRKGA best on 3, SA on 3).
- The large savings come from the **fleet**: on 40/2 BRKGA's downsizing step replaced the
  light truck (2 400 TL) by a panel van (1 500 TL); on 120/6 SA moved to a cheaper
  two-vehicle fleet and accepted 33 rehandlings (660 TL), a trade-off the monetised
  objective explicitly allows.
- The small savings (10–40 TL) are better centre of gravity and fewer rehandlings.
- Cost: seconds to tens of seconds versus well under a second for the heuristic.

Six instances are not a benchmark; see [RESULTS E1/E2](RESULTS.md) for the systematic
comparison and convergence curves.

## 11. Exact CP-SAT model and optimality gap

`cargo_loading.exact.solve_exact(instance, time_limit=60)`; experiment:
`python scripts/gap_experiment.py`.

**Why.** A heuristic's result means little without knowing how far from the best possible
it is. For small instances an exact solver can *prove* the optimum, and the **optimality
gap** `(Z_heuristic − Z_opt) / Z_opt` measures the heuristic's quality.

**Scope (deliberately narrow so that optimality can be proven).** One vehicle; vehicle
types are tried from cheapest to most expensive and the first one that can carry
everything is the cost-optimal single-vehicle choice. Integer coordinates (cm). Instances
of 6–8 parcels usually solve in well under a minute.

**Model (CP-SAT, constraint programming with a SAT engine).**
- Variables: position x, y, z and a rotation Boolean per parcel.
- For every pair of parcels, six *reified* Booleans ("i is left of j" ⇔ x_i + l_i ≤ x_j,
  and similarly behind/below in both directions); non-overlap = at least one is true.
- Support: "j stands on i" ⇔ footprints overlap ∧ z_j = z_i + h_i; the contact area is the
  product of the x- and y-overlap; the areas must cover ≥ 80 % of j's base unless j is on
  the floor. Nothing stands on a soft parcel. Payload ≤ max.
- Load on top (**conservative**): the total weight of all parcels above parcel i whose
  footprint overlaps i's ≤ `max_load_on_top_i`. The validator's area-proportional flow
  cannot be written linearly; this simpler rule covers weight standing over i, and every
  model solution is re-checked by the independent validator (all were valid).

**Objective.** CP-SAT needs a linear integer objective, so the gap is measured on a
linear version of Z, applied identically to *every* method:

```
Z_lin = vehicle cost + α · P + β · D₁
```

- P = number of direct blocking pairs (later-stop parcel on top of, or between the door
  and, an earlier-stop parcel). It is 0 exactly when the rehandling KPI is 0.
- D₁ = (|c_x − L/2| / (L/2) + |c_y − W/2| / (W/2)) / 2 – the L1 version of the CoG
  deviation (the KPI uses the Euclidean version, which has a square root).

**Experiment** (`scripts/gap_experiment.py`, results in
[`results/gap.csv`](../results/gap.csv)): 6 and 8 parcels × seeds 0–4, 3 stops, CP-SAT
limit 60 s, BRKGA/SA with 100 evaluations.
- *roomy*: default generator and fleet – the parcels always fit one panel van.
- *tight*: the only vehicle is a scaled-down van ("mini", 1 000 TL) whose volume is the
  parcel volume ÷ 0.6. 4 of 10 tight instances cannot be packed into one mini at all
  (CP-SAT proves INFEASIBLE) and are outside the single-vehicle scope.

The full table (current run) is in [RESULTS E6](RESULTS.md#e6--optimality-gap-on-small-instances).
In short:
- *Roomy:* CP-SAT proved the optimum on 9 of 10 instances. Extreme Points, BRKGA and SA
  always used the optimal vehicle; their 1–6 % gap is centre of gravity only (the optimum
  balances the load exactly, D₁ = 0), and the metaheuristics close about a quarter of the
  heuristic's gap. One first-fit run needed a second van.
- *Tight:* on the 6 instances where one vehicle is provably enough, the greedy heuristic
  found that one-vehicle plan once, BRKGA 4 times and SA 3 times (100 evaluations); all
  other runs used two vehicles (≈ 100 % gap).

**What the gap analysis changed.** The first run (before the stop-mixing gene) gave a mean
tight gap of 49.5 % for BRKGA and 66.2 % for SA. On tight instance 6/0 *no* strictly
stop-ordered loading sequence (all 26 244 combinations of within-stop orders and
orientation preferences were tried) fits one vehicle, but a sequence that loads one
parcel ahead of its stop does. The decoder could therefore never reach the optimum.
Adding the stop-mixing gene lowered the mean tight gap to 34.5 % (BRKGA) and 50.0 % (SA);
instances 6/0 and 6/3 remain unsolved within 100 evaluations. The final review also
raised γ from exactly one trip to 1.1 trips (a tie had let the search leave a parcel
behind instead of using a second vehicle); the figures above are from the rerun.

**Limitations.**
- Single vehicle only; multi-vehicle exact models grow much faster (assignment × pairs).
- The conservative load-on-top rule makes the model slightly stricter than the
  validator, so "optimal" means optimal for the model; a heuristic could in principle
  find a plan the model forbids (a negative gap). None occurred.
- CP-SAT runs with 8 parallel workers, so its runtime (not its optimum) varies between
  runs: most instances take well under 2 s, but the same roomy instance was proven
  optimal in ~9 s in one run and not within the 60 s limit in another.
- 6–8 parcels are far from real loads; the gap of the heuristics on large instances is
  unknown (only lower bounds are available there).
