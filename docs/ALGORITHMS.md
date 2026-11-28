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
soft-parcel violations in 30 test runs) before the rule above was added.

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
both fast and dense, and it is the usual *decoder* inside metaheuristics (Phase 4 will
search over the order and orientations and let EP build the plan). Putting the
blocking count first in the score turns LIFO from an afterthought into the main goal.

**Complexity.** Up to ~9 new points per placed box, so E = O(n); each parcel costs
O(E · n) vectorised work, O(n² · E) = O(n³) elementary operations per vehicle in the
worst case. Measured: 150 parcels ≈ 0.3 s, 250 parcels ≈ 2 s on a laptop (see
`run_demo.py`).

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
expensive than "largest vehicle type only", and strictly cheaper on 28.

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

**Measured comparison** (8 seeds, 150 parcels, 30 % soft, 5 stops, fleet selection on,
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
This is a small experiment on synthetic data; Phase 7 repeats it with more instances and
soft ratios.
