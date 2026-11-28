"""Simulated annealing over the random-key decoder."""

from __future__ import annotations

import numpy as np
import pytest

from cargo_loading.generator import DEFAULT_FLEET, generate_instance
from cargo_loading.meta.decoder import Decoder, heuristic_keys
from cargo_loading.meta.sa import Neighbourhood, SAParams, simulated_annealing
from cargo_loading.models import Instance
from cargo_loading.solver import solve
from cargo_loading.validator import validate

VAN = DEFAULT_FLEET[0]


def fleet_decoder(inst: Instance) -> Decoder:
    """Decoder on the fleet the plain heuristic selected for this instance."""
    sol = solve(inst, "extreme_points")
    vehicles = [inst.vehicle_by_id()[lv.vehicle_id] for lv in sol.loads]
    return Decoder(inst, vehicles)


def test_same_seed_is_reproducible() -> None:
    """Two runs with the same seed and budget return identical keys, z and history."""
    inst = generate_instance(n_cargos=20, seed=1)
    params = SAParams(max_evals=40)
    a = simulated_annealing(Decoder(inst, [VAN]), seed=7, params=params)
    b = simulated_annealing(Decoder(inst, [VAN]), seed=7, params=params)
    assert np.array_equal(a.best_keys, b.best_keys)
    assert a.best.z == b.best.z
    assert a.history == b.history
    assert (a.accepted, a.improved) == (b.accepted, b.improved)


@pytest.mark.parametrize("seed", [0, 3, 8])
def test_never_worse_than_heuristic_and_valid(seed: int) -> None:
    """SA's best is never worse than the heuristic start, passes the validator, stays complete."""
    inst = generate_instance(n_cargos=25, n_stops=4, seed=seed)
    dec = fleet_decoder(inst)
    start = Decoder(inst, dec.vehicles).decode(heuristic_keys(dec.cargos))
    res = simulated_annealing(dec, seed=seed, params=SAParams(max_evals=40))
    assert res.best.z <= start.z + 1e-9
    assert res.history[0] == (1, pytest.approx(start.z))
    report = validate(inst, res.best.solution, allow_unassigned=True)
    assert report.is_valid, report.summary()
    if not start.solution.unassigned:
        assert res.best.solution.unassigned == []


@pytest.mark.parametrize("max_evals", [1, 5, 30])
def test_respects_evaluation_budget(max_evals: int) -> None:
    """The decoder is called at most max_evals times, calibration included."""
    inst = generate_instance(n_cargos=15, seed=2)
    dec = Decoder(inst, [VAN])
    res = simulated_annealing(dec, seed=0, params=SAParams(max_evals=max_evals))
    assert dec.evaluations <= max_evals
    assert res.evaluations == dec.evaluations


def test_swap_only_touches_same_stop_order_keys() -> None:
    """A swap exchanges the order keys of two same-stop parcels and nothing else."""
    inst = generate_instance(n_cargos=30, n_stops=5, seed=4)
    dec = Decoder(inst, [VAN])
    nb = Neighbourhood(dec)
    rng = np.random.default_rng(0)
    keys = rng.random(dec.size)
    for _ in range(200):
        new = nb.swap(keys, rng)
        changed = np.flatnonzero(new != keys)
        assert len(changed) == 2 and changed.max() < dec.n
        i, j = changed
        assert dec.cargos[i].stop == dec.cargos[j].stop
        assert new[i] == keys[j] and new[j] == keys[i]


def test_rotate_only_touches_rotatable_non_square_parcels() -> None:
    """A rotate move re-draws one orientation key of a parcel for which rotation matters."""
    inst = generate_instance(n_cargos=30, seed=4)
    dec = Decoder(inst, [VAN])
    nb = Neighbourhood(dec)
    rng = np.random.default_rng(1)
    keys = rng.random(dec.size)
    for _ in range(100):
        changed = np.flatnonzero(nb.rotate(keys, rng) != keys)
        assert len(changed) == 1 and changed[0] >= dec.n
        c = dec.cargos[changed[0] - dec.n]
        assert c.can_rotate and c.length != c.width


def test_finds_strictly_better_plan_than_heuristic() -> None:
    """On a 30-parcel, one-van case the heuristic leaves a parcel behind; SA loads all of them.

    Found by scanning generate_instance(n_cargos=25..40, seed=0..20) with one V1 van:
    the heuristic leaves a parcel here (z ≈ 5733 TL, the γ penalty dominates), SA with
    seed 0 finds a complete plan (z ≈ 1506 TL). In that scan SA improved z on every
    instance, but usually only by 10–40 TL (rehandling / centre-of-gravity terms).
    """
    inst = generate_instance(n_cargos=30, seed=5)
    dec = Decoder(inst, [VAN])
    res = simulated_annealing(dec, seed=0, params=SAParams(max_evals=30))
    start_z = res.history[0][1]
    assert res.best.z < start_z - 1000  # an unassigned parcel was avoided
    assert res.best.solution.unassigned == []
    assert validate(inst, res.best.solution).is_valid
