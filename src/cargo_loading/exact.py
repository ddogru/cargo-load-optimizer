"""Exact CP-SAT model for small instances, used to measure the heuristics' optimality gap.

Scope (deliberately narrow so that optimality can be *proven* in seconds):

* **one vehicle** – vehicle types are tried from cheapest to most expensive; the first
  type for which a complete plan exists is the cost-optimal single-vehicle choice;
* small instances (≈ up to 8–10 parcels; the number of pair variables grows as n²);
* integer coordinates in cm (the generator produces integer dimensions).

Model (all relations between two parcels i, j are fully reified Booleans):

* `left[i][j]` ⇔ x_i + l_i ≤ x_j, `behind[i][j]` ⇔ y_i + w_i ≤ y_j,
  `below[i][j]` ⇔ z_i + h_i ≤ z_j; non-overlap: at least one of the six is true.
* rotation: l_i = L_i + r_i·(W_i − L_i), w_i = W_i + r_i·(L_i − W_i), r_i = 0 if not allowed.
* support: `on[i][j]` (j stands on i) ⇔ footprints overlap ∧ z_j = z_i + h_i; the contact
  area is the product of the x and y overlaps; for z_j > 0 the contact areas must sum to
  at least `support_ratio` of j's base area. Nothing stands on a soft parcel.
* payload: Σ weight ≤ max_payload.
* load on top (**conservative**): the total weight of all parcels above parcel i whose
  footprint overlaps i's must not exceed `max_load_on_top_i`. This is at least as strict
  as the validator's contact-flow rule for weight that sits over i, but weight can also
  reach i sideways through a chain of partial contacts, so every model solution is
  re-checked with the independent validator (`ExactResult.valid`).

Objective (linear, integer – CP-SAT cannot handle the square root in the CoG KPI):

    Z_lin = vehicle cost + α · P + β · D₁

* P = number of **direct blocking pairs** (a later-stop parcel on top of, or between the
  door and, an earlier-stop parcel). It is 0 exactly when the rehandling KPI is 0.
* D₁ = (|c_x − L/2| / (L/2) + |c_y − W/2| / (W/2)) / 2 – the L1 version of the CoG
  deviation, also in [0, 1].

The gap of any plan is measured on this same Z_lin (`linear_objective`), so heuristic and
exact solution are scored identically.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .geometry import TOL, overlap_xy, overlap_yz
from .models import CargoKind, Instance, Vehicle
from .objective import ObjectiveConfig
from .solution import LoadedVehicle, Placement, Solution
from .validator import validate

W_SCALE = 10  # weights are stored in 0.1 kg units in the model
MONEY_SCALE = 100  # alpha, beta, cost in 0.01 TL


@dataclass
class ExactResult:
    status: str  # OPTIMAL, FEASIBLE, INFEASIBLE (all types), UNKNOWN
    solution: Solution | None
    z_lin: float | None  # objective of the solution (TL)
    bound: float | None  # proven lower bound on Z_lin (TL)
    vehicle_id: str | None
    runtime_s: float
    valid: bool | None  # independent validator verdict on the solution
    log: list[dict] = field(default_factory=list)  # per vehicle type tried


# --------------------------------------------------------------------- linear objective


def blocking_pairs(instance: Instance, load: LoadedVehicle, tol: float = TOL) -> int:
    """Number of (earlier-stop, later-stop) pairs where the later one blocks the earlier."""
    cargos = instance.cargo_by_id()
    ps = [(p, cargos[p.cargo_id]) for p in load.placements]
    count = 0
    for pi, ci in ps:
        for pj, cj in ps:
            if cj.stop <= ci.stop:
                continue
            on_top = pj.z >= pi.z2 - tol and overlap_xy(pi, pj) > tol
            in_front = pj.x >= pi.x2 - tol and overlap_yz(pi, pj) > tol
            count += on_top or in_front
    return count


def cog_l1(instance: Instance, load: LoadedVehicle) -> float:
    """L1 centre-of-gravity deviation D₁ ∈ [0, 1] of one vehicle (0 if empty)."""
    cargos = instance.cargo_by_id()
    v = instance.vehicle_by_id()[load.vehicle_id]
    tot = sum(cargos[p.cargo_id].weight for p in load.placements)
    if tot <= 0:
        return 0.0
    cx = sum(cargos[p.cargo_id].weight * (p.x + p.length / 2) for p in load.placements) / tot
    cy = sum(cargos[p.cargo_id].weight * (p.y + p.width / 2) for p in load.placements) / tot
    return (abs(cx - v.length / 2) / (v.length / 2) + abs(cy - v.width / 2) / (v.width / 2)) / 2


def linear_objective(
    instance: Instance, solution: Solution, config: ObjectiveConfig | None = None
) -> float:
    """Z_lin of any plan (TL): cost + α·P + β·D₁ (+ γ per unassigned parcel).

    For several vehicles, D₁ is weight-averaged like the CoG KPI.
    """
    cfg = config or ObjectiveConfig()
    by_id = instance.vehicle_by_id()
    cargos = instance.cargo_by_id()
    cost = sum(by_id[lv.vehicle_id].cost for lv in solution.loads)
    pairs = sum(blocking_pairs(instance, lv) for lv in solution.loads)
    weights = [sum(cargos[p.cargo_id].weight for p in lv.placements) for lv in solution.loads]
    d = sum(w * cog_l1(instance, lv) for w, lv in zip(weights, solution.loads, strict=True))
    d = d / sum(weights) if sum(weights) > 0 else 0.0
    return (
        cost
        + cfg.alpha * pairs
        + cfg.beta(instance) * d
        + cfg.gamma(instance) * len(solution.unassigned)
    )


def gap(z: float, z_opt: float) -> float:
    """Relative optimality gap (z − z_opt) / z_opt."""
    return (z - z_opt) / z_opt if z_opt else 0.0


# ------------------------------------------------------------------------- the model


def solve_exact(
    instance: Instance,
    *,
    support_ratio: float = 0.8,
    time_limit: float = 60.0,
    config: ObjectiveConfig | None = None,
    workers: int = 8,
    seed: int = 0,
) -> ExactResult:
    """Cheapest single vehicle that can carry everything, with min α·P + β·D₁ inside it."""
    t0 = time.perf_counter()
    log: list[dict] = []
    for v in sorted(instance.vehicles, key=lambda v: (v.cost, v.id)):
        remaining = max(1.0, time_limit - (time.perf_counter() - t0))
        res = _solve_one(instance, v, support_ratio, remaining, config, workers, seed)
        log.append({"vehicle": v.id, "status": res.status, "z_lin": res.z_lin})
        if res.status in ("OPTIMAL", "FEASIBLE"):
            res.runtime_s = time.perf_counter() - t0
            res.log = log
            return res
        if res.status != "INFEASIBLE":  # UNKNOWN: time ran out, we cannot claim anything
            return ExactResult(
                "UNKNOWN", None, None, None, None, time.perf_counter() - t0, None, log
            )
    return ExactResult("INFEASIBLE", None, None, None, None, time.perf_counter() - t0, None, log)


def _solve_one(
    instance: Instance,
    vehicle: Vehicle,
    support_ratio: float,
    time_limit: float,
    config: ObjectiveConfig | None,
    workers: int,
    seed: int,
) -> ExactResult:
    from ortools.sat.python import cp_model  # optional dependency: pip install -e ".[exact]"

    cfg = config or ObjectiveConfig()
    cs = instance.cargos
    n = len(cs)
    L, W, H = (int(round(d)) for d in (vehicle.length, vehicle.width, vehicle.height))
    dims = [(int(round(c.length)), int(round(c.width)), int(round(c.height))) for c in cs]
    wts = [int(round(c.weight * W_SCALE)) for c in cs]

    # quick exits that CP-SAT would also find, but slower
    if sum(c.weight for c in cs) > vehicle.max_payload + TOL:
        return ExactResult("INFEASIBLE", None, None, None, vehicle.id, 0.0, None)

    m = cp_model.CpModel()
    x, y, z, r, ln, wd = [], [], [], [], [], []
    for i, c in enumerate(cs):
        li, wi, hi = dims[i]
        rot = m.NewBoolVar(f"r{i}") if c.can_rotate and li != wi else m.NewConstant(0)
        lv = m.NewIntVar(min(li, wi), max(li, wi), f"l{i}")
        wv = m.NewIntVar(min(li, wi), max(li, wi), f"w{i}")
        m.Add(lv == li + rot * (wi - li))
        m.Add(wv == wi + rot * (li - wi))
        x.append(m.NewIntVar(0, L, f"x{i}"))
        y.append(m.NewIntVar(0, W, f"y{i}"))
        z.append(m.NewIntVar(0, H, f"z{i}"))
        m.Add(x[i] + lv <= L)
        m.Add(y[i] + wv <= W)
        m.Add(z[i] + hi <= H)
        r.append(rot)
        ln.append(lv)
        wd.append(wv)
    h = [d[2] for d in dims]

    def reified_le(a, b, name):  # Boolean b ⇔ (a ≤ b_expr)
        lit = m.NewBoolVar(name)
        m.Add(a <= b).OnlyEnforceIf(lit)
        m.Add(a > b).OnlyEnforceIf(lit.Not())
        return lit

    left = [[None] * n for _ in range(n)]
    behind = [[None] * n for _ in range(n)]
    below = [[None] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i != j:
                left[i][j] = reified_le(x[i] + ln[i], x[j], f"lx{i}_{j}")
                behind[i][j] = reified_le(y[i] + wd[i], y[j], f"ly{i}_{j}")
                below[i][j] = reified_le(z[i] + h[i], z[j], f"lz{i}_{j}")
    for i in range(n):
        for j in range(i + 1, n):
            m.AddBoolOr(
                [left[i][j], left[j][i], behind[i][j], behind[j][i], below[i][j], below[j][i]]
            )

    # footprint (x–y) and door-plane (y–z) overlaps as Booleans
    xyover = [[None] * n for _ in range(n)]
    yzover = [[None] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            a = m.NewBoolVar(f"xy{i}_{j}")
            m.AddBoolAnd(
                [left[i][j].Not(), left[j][i].Not(), behind[i][j].Not(), behind[j][i].Not()]
            ).OnlyEnforceIf(a)
            m.AddBoolOr([left[i][j], left[j][i], behind[i][j], behind[j][i]]).OnlyEnforceIf(a.Not())
            xyover[i][j] = xyover[j][i] = a
            b = m.NewBoolVar(f"yz{i}_{j}")
            m.AddBoolAnd(
                [behind[i][j].Not(), behind[j][i].Not(), below[i][j].Not(), below[j][i].Not()]
            ).OnlyEnforceIf(b)
            m.AddBoolOr([behind[i][j], behind[j][i], below[i][j], below[j][i]]).OnlyEnforceIf(
                b.Not()
            )
            yzover[i][j] = yzover[j][i] = b

    # support: on[i][j] = j stands on i
    on_floor = []
    for j in range(n):
        g = m.NewBoolVar(f"floor{j}")
        m.Add(z[j] == 0).OnlyEnforceIf(g)
        m.Add(z[j] > 0).OnlyEnforceIf(g.Not())
        on_floor.append(g)
    contact_terms: list[list] = [[] for _ in range(n)]
    for j in range(n):
        for i in range(n):
            if i == j:
                continue
            level = m.NewBoolVar(f"lvl{i}_{j}")
            m.Add(z[j] == z[i] + h[i]).OnlyEnforceIf(level)
            m.Add(z[j] != z[i] + h[i]).OnlyEnforceIf(level.Not())
            on = m.NewBoolVar(f"on{i}_{j}")
            m.AddBoolAnd([level, xyover[i][j]]).OnlyEnforceIf(on)
            m.AddBoolOr([level.Not(), xyover[i][j].Not()]).OnlyEnforceIf(on.Not())
            if cs[i].kind is CargoKind.SOFT:
                m.Add(on == 0)  # nothing may stand on a soft parcel
                continue
            # overlap lengths (only meaningful when `on` is true)
            ox = m.NewIntVar(-L, L, f"ox{i}_{j}")
            oy = m.NewIntVar(-W, W, f"oy{i}_{j}")
            m.AddMinEquality(hx := m.NewIntVar(0, L, f"hx{i}_{j}"), [x[i] + ln[i], x[j] + ln[j]])
            m.AddMaxEquality(lx := m.NewIntVar(0, L, f"lxm{i}_{j}"), [x[i], x[j]])
            m.AddMinEquality(hy := m.NewIntVar(0, W, f"hy{i}_{j}"), [y[i] + wd[i], y[j] + wd[j]])
            m.AddMaxEquality(ly := m.NewIntVar(0, W, f"lym{i}_{j}"), [y[i], y[j]])
            m.Add(ox == hx - lx)
            m.Add(oy == hy - ly)
            oxp = m.NewIntVar(0, L, f"oxp{i}_{j}")
            oyp = m.NewIntVar(0, W, f"oyp{i}_{j}")
            m.AddMaxEquality(oxp, [ox, 0])
            m.AddMaxEquality(oyp, [oy, 0])
            area = m.NewIntVar(0, L * W, f"a{i}_{j}")
            m.AddMultiplicationEquality(area, [oxp, oyp])
            supp = m.NewIntVar(0, L * W, f"s{i}_{j}")
            m.Add(supp == area).OnlyEnforceIf(on)
            m.Add(supp == 0).OnlyEnforceIf(on.Not())
            contact_terms[j].append(supp)
    ratio_pct = int(round(support_ratio * 100))
    for j in range(n):
        base = dims[j][0] * dims[j][1]
        m.Add(100 * sum(contact_terms[j]) >= ratio_pct * base).OnlyEnforceIf(on_floor[j].Not())

    # load on top (conservative, see module docstring)
    for i in range(n):
        if cs[i].kind is CargoKind.SOFT:
            continue
        cap = int(round(cs[i].max_load_on_top * W_SCALE)) if cs[i].max_load_on_top < 1e8 else None
        if cap is None:
            continue
        above = []
        for j in range(n):
            if j == i:
                continue
            a = m.NewBoolVar(f"ab{i}_{j}")
            m.AddBoolAnd([below[i][j], xyover[i][j]]).OnlyEnforceIf(a)
            m.AddBoolOr([below[i][j].Not(), xyover[i][j].Not()]).OnlyEnforceIf(a.Not())
            above.append(wts[j] * a)
        m.Add(sum(above) <= cap)

    # objective: blocking pairs and L1 centre of gravity
    pair_lits = []
    for i in range(n):
        for j in range(n):
            if i == j or cs[j].stop <= cs[i].stop:
                continue
            on_top = m.NewBoolVar(f"bt{i}_{j}")
            m.AddBoolAnd([below[i][j], xyover[i][j]]).OnlyEnforceIf(on_top)
            m.AddBoolOr([below[i][j].Not(), xyover[i][j].Not()]).OnlyEnforceIf(on_top.Not())
            front = m.NewBoolVar(f"bf{i}_{j}")
            m.AddBoolAnd([left[i][j], yzover[i][j]]).OnlyEnforceIf(front)
            m.AddBoolOr([left[i][j].Not(), yzover[i][j].Not()]).OnlyEnforceIf(front.Not())
            blk = m.NewBoolVar(f"blk{i}_{j}")
            m.AddBoolOr([on_top, front]).OnlyEnforceIf(blk)
            m.AddBoolAnd([on_top.Not(), front.Not()]).OnlyEnforceIf(blk.Not())
            pair_lits.append(blk)

    wtot = sum(wts)
    # 2·Σw(x + l/2) − Wtot·L  =  Σw(2x + l) − Wtot·L ; same for y
    big = 2 * wtot * (L + W) + 1
    dx = m.NewIntVar(-big, big, "dx")
    dy = m.NewIntVar(-big, big, "dy")
    m.Add(dx == sum(wts[i] * (2 * x[i] + ln[i]) for i in range(n)) - wtot * L)
    m.Add(dy == sum(wts[i] * (2 * y[i] + wd[i]) for i in range(n)) - wtot * W)
    adx = m.NewIntVar(0, big, "adx")
    ady = m.NewIntVar(0, big, "ady")
    m.AddAbsEquality(adx, dx)
    m.AddAbsEquality(ady, dy)
    # D1 = (|dx|/(Wtot·L) + |dy|/(Wtot·W)) / 2 = (|dx|·W + |dy|·L) / (2·Wtot·L·W)
    # Multiply the whole objective by K = 2·Wtot·L·W to stay integer.
    K = 2 * wtot * L * W if wtot > 0 else 1
    alpha = int(round(cfg.alpha * MONEY_SCALE))
    beta = int(round(cfg.beta(instance) * MONEY_SCALE))
    m.Minimize(alpha * K * sum(pair_lits) + beta * (adx * W + ady * L))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit)
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = seed
    t0 = time.perf_counter()
    st = solver.Solve(m)
    elapsed = time.perf_counter() - t0
    name = solver.StatusName(st)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return ExactResult(name, None, None, None, vehicle.id, elapsed, None)

    placements = [
        Placement.of(
            c, solver.Value(x[i]), solver.Value(y[i]), solver.Value(z[i]), bool(solver.Value(r[i]))
        )
        for i, c in enumerate(cs)
    ]
    sol = Solution(
        instance_name=instance.name,
        loads=[LoadedVehicle(f"{vehicle.id}#1", vehicle.id, placements)],
        algorithm="exact_cpsat",
        runtime_s=elapsed,
        meta={"status": name, "vehicle": vehicle.id},
    )
    scale = MONEY_SCALE * K
    bound = vehicle.cost + solver.BestObjectiveBound() / scale
    report = validate(instance, sol, support_ratio=support_ratio)
    return ExactResult(
        name,
        sol,
        linear_objective(instance, sol, cfg),
        bound,
        vehicle.id,
        elapsed,
        report.is_valid,
    )
