# Problem definition (v1.0)

This document is the single source of truth for what a *valid* and a *good* loading plan
is. The validator (`cargo_loading.validator`) and the KPI module (`cargo_loading.kpi`)
implement exactly the rules written here. Terms in **bold** are explained in
[GLOSSARY.md](GLOSSARY.md).

## 1. Goal

For a delivery route that is **given** (only the order of stops 1, 2, 3, ... is used):

1. choose which vehicles to use and assign every parcel to one of them, and
2. place every parcel in 3D inside its vehicle,

so that all hard constraints hold and the objective (cost + penalties) is as small as
possible. Academically this is the route-fixed subproblem of the **3L-CVRP**:
heterogeneous-fleet 3D bin packing with a **LIFO** / delivery-order constraint.

> **LIFO is a soft constraint here.** In much of the 3L-CVRP literature LIFO is *hard*
> (a plan that needs any rehandling is infeasible). This project allows it and charges
> α TL per rehandling instead (§6.1, §7), because in practice a driver can move a parcel
> – at a cost – and a hard rule would sometimes force an extra vehicle for one parcel.

## 2. Inputs

**Parcel (`Cargo`)**

| Field | Unit | Meaning |
|---|---|---|
| `id` | – | unique identifier |
| `length`, `width`, `height` | cm | dimensions in the parcel's reference orientation |
| `weight` | kg | |
| `stop` | – | stop where the parcel is delivered, `1..num_stops` (1 = first stop) |
| `fragile` | – | informational flag; protection is expressed through `max_load_on_top` |
| `max_load_on_top` | kg | maximum total weight the parcel may carry on its top face |
| `can_rotate` | – | `True`: may be turned 90° in the horizontal plane (length ↔ width) |
| `kind` | – | `box` (rigid) or `soft` (bag/sack: nothing may be placed on it) |

**Vehicle type (`Vehicle`)**: `id`, `name`, inner `length`, `width`, `height` (cm),
`max_payload` (kg), `cost` (TL per trip, example values), `available` (number of vehicles
of this type; `null` = unlimited).

**Instance**: `name`, `num_stops`, `cargos`, `vehicles`.

## 3. Coordinate system and orientation

- `x` = vehicle length, `x = 0` is the cab wall, `x = L` is the rear door.
- `y` = width, `z` = height (floor at `z = 0`).
- A placed parcel occupies the axis-parallel box
  `[x, x+l) × [y, y+w) × [z, z+h)` where `(l, w, h)` are its placed dimensions.
- Parcels are **never tipped over**: `h` is always the parcel's `height`.
  The only allowed rotation is 90° around the vertical axis, which swaps `l` and `w`.
  `can_rotate = False` forbids even that.

## 4. Output (`Solution`)

A solution lists the used vehicles (`LoadedVehicle`: a unique `uid`, the vehicle type
`vehicle_id`) and, for each, the `Placement`s: `cargo_id`, `x, y, z`, placed
`length, width, height`, and `rotated`. Parcels that could not be loaded are listed in
`unassigned`. Algorithm name and runtime are stored for reporting.

## 5. Hard constraints (a violation makes the plan invalid)

Numerical tolerance `tol = 1e-6` cm is used in every comparison.

| # | Code | Rule |
|---|---|---|
| H0 | `UNKNOWN_CARGO`, `DUPLICATE_CARGO`, `UNASSIGNED_CARGO`, `UNKNOWN_VEHICLE`, `DUPLICATE_VEHICLE_UID`, `FLEET_LIMIT`, `DIMENSION_MISMATCH` | Bookkeeping: every parcel of the instance appears exactly once (unassigned parcels are a violation unless explicitly allowed; a parcel missing from the plan altogether is always a violation); vehicle types exist; vehicle uids are unique; at most `available` vehicles per type are used; placed dimensions match the parcel's dimensions in the stated orientation. |
| H1 | `OUT_OF_BOUNDS` | The parcel lies completely inside the vehicle: `0 ≤ x`, `x + l ≤ L`, same for `y`/`W`, `z`/`H`. |
| H2 | `OVERLAP` | Two parcels in the same vehicle do not intersect. Touching faces are allowed; an intersection counts only if it is larger than `tol` in **all three** axes. |
| H3 | `INSUFFICIENT_SUPPORT` | A parcel with `z > 0` must have at least `support_ratio` (default **0.80**) of its base area `l·w` resting on top faces of parcels directly below it. "Directly below": the other parcel's top face is at the same height (`|z_j + h_j − z_i| ≤ tol`); the supported area is the sum of the overlaps of the two footprints in the `x–y` plane. Parcels at `z = 0` stand on the floor. |
| H4 | `PAYLOAD_EXCEEDED` | Total weight in a vehicle ≤ `max_payload`. |
| H5 | `LOAD_ON_TOP_EXCEEDED` | The weight resting on a parcel's top face ≤ its `max_load_on_top` (see §5.1). |
| H6 | `SOFT_LOADED_ON_TOP` | No parcel may rest on a `soft` parcel (any positive contact area on its top face). |
| H7 | `ROTATION_NOT_ALLOWED` | A parcel with `can_rotate = False` is placed with `rotated = False`. |

### 5.1 How the load on top is computed (H5)

A parcel's weight flows down only through contact faces:

1. Process parcels from the highest base (`z`) to the lowest.
2. Each parcel `i` carries `T_i = weight_i + R_i`, where `R_i` is what it receives from
   above.
3. `T_i` is split among the parcels directly below `i`, **in proportion to the contact
   area** with each of them.
4. H5 requires `R_j ≤ max_load_on_top_j` for every parcel `j`.

So a heavy box on top of a stack loads every box below it, not only the one it touches.
*Alternative considered:* "sum of all weights above the footprint". It is simpler but
over-counts loads that a neighbouring stack actually carries, so it would reject
physically fine plans.

## 6. Soft constraints (penalised in the objective)

### 6.1 Rehandling (LIFO)

At stop `s` the parcels with `stop = s` are unloaded through the rear door. A parcel `j`
that is still needed later (`stop_j > s`) **blocks** a parcel `i` with `stop_i = s` if

- **(a) it is on top of `i`:** `z_j ≥ z_i + h_i − tol` and their `x–y` footprints overlap
  with positive area, or
- **(b) it is in the way to the door:** `x_j ≥ x_i + l_i − tol` and their `y–z`
  projections overlap with positive area.

Blocking is transitive: to move a blocker, the later-stop parcels blocking *it* must be
moved too. The set `B_s` of parcels that must be moved at stop `s` is the closure of
these relations, restricted to later-stop parcels. Moved parcels are put back and stay
in the vehicle.

`rehandling = Σ_s |B_s|` (summed over stops and vehicles). Parcels of the same stop never
count, because they are unloaded anyway. A plan in perfect LIFO order has `rehandling = 0`.

### 6.2 Centre of gravity (CoG) deviation

For a vehicle `k` with load weight `W_k > 0` and CoG `(c_x, c_y)` (weight-averaged box
centres), the target is the floor centre `(L/2, W/2)`:

```
D_k = sqrt( ((c_x − L/2) / (L/2))² + ((c_y − W/2) / (W/2))² ) / sqrt(2)     ∈ [0, 1]
D   = Σ_k W_k · D_k / Σ_k W_k
```

`D = 0` means perfectly centred, `D = 1` means the CoG is in a corner. The CoG height
`c_z / H` is reported as a KPI but not penalised.

## 7. Objective

Two variants are implemented, configured in `configs/default.toml`:

**Monetised (default)** – every term is in TL, so the weights have a physical meaning:

```
Z = Σ vehicle trip cost  +  α · rehandling  +  β · D  +  γ · (number of unassigned parcels)
```

- `α` (TL per rehandling) = `minutes_per_rehandling × labour_cost_per_minute`.
  Default: 2 min × 10 TL/min = **20 TL** (assumption: one driver moves one parcel out and
  back in about two minutes; the minute cost covers labour and the idling vehicle).
- `β` (TL for a fully off-centre load) = `cog_penalty_ratio × cheapest vehicle cost`.
  Default 0.10 → 150 TL with the example fleet. A plan with `D = 0.2` therefore pays 30 TL.
- `γ` (TL per parcel left behind) = `unassigned_penalty_ratio × most expensive vehicle
  cost`. Default **1.1**: leaving a parcel always costs more than sending one more vehicle
  of any type, so a complete plan wins whenever one is found. (The first default, 1.0,
  let the two *tie*; on tight instances the search then sometimes returned a plan with a
  parcel left behind – found in the final documentation review and changed.)

**Simple** – a plain weighted sum of raw values
`Z = w_cost · cost + w_rh · rehandling + w_cog · D + w_un · unassigned`.
It is kept as the naive baseline; both designs are compared in
[RESULTS E5](RESULTS.md#e5--objective-design-simple-vs-monetised).

*Why monetised:* the raw terms have different units (TL, count, dimensionless) and very
different magnitudes, so the weights of the simple sum have no meaning and must be tuned
per instance. Converting everything to TL makes trade-offs explainable ("one rehandling
is worth 20 TL, so it is never worth a second vehicle").

## 8. KPIs

Volume utilisation (loaded volume / volume of used vehicles), weight utilisation (loaded
weight / payload of used vehicles), number of vehicles, total cost, rehandling, CoG
deviation `D`, unassigned parcels, computation time.

## 9. Assumptions

- All parcels are rectangular boxes with exactly known dimensions.
- Vehicles are empty at the start, have one compartment and a rear door.
- The delivery order does not change.
- Fleet values in the generator are approximate examples, not real operator data.

## 10. Out of scope (future work)

Route generation, time windows, axle-load limits, incompatible cargo types, irregularly
shaped parcels, vertical (tipping) rotations.

---

*Changes from v0.1:* support rule and load-on-top flow made precise; rehandling and CoG
defined numerically; `can_rotate = False` now clearly means "no rotation at all" (no
parcel is ever tipped); `available` added to vehicles; soft parcels handled by dedicated
strategies (Phase 3) instead of "crushable box".
