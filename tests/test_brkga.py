"""BRKGA, the shared decoder and the improve() glue."""

from __future__ import annotations

import numpy as np
import pytest

from cargo_loading.generator import generate_instance
from cargo_loading.kpi import compute_kpis
from cargo_loading.meta.brkga import BRKGAParams, brkga
from cargo_loading.meta.decoder import Decoder, heuristic_keys
from cargo_loading.objective import evaluate
from cargo_loading.solver import solve
from cargo_loading.validator import validate


def _decoder(n: int, seed: int) -> Decoder:
    inst = generate_instance(n_cargos=n, seed=seed)
    start = solve(inst, "extreme_points")
    return Decoder(inst, [inst.vehicle_by_id()[lv.vehicle_id] for lv in start.loads])


def test_heuristic_keys_reproduce_the_greedy_plan() -> None:
    """Decoding the seed chromosome gives exactly the Extreme Points heuristic's objective."""
    inst = generate_instance(n_cargos=40, seed=3)
    start = solve(inst, "extreme_points")
    dec = Decoder(inst, [inst.vehicle_by_id()[lv.vehicle_id] for lv in start.loads])
    z_start = evaluate(inst, compute_kpis(inst, start)).total
    assert dec.decode(heuristic_keys(inst.cargos)).z == pytest.approx(z_start)


@pytest.mark.parametrize("seed", range(5))
def test_any_key_vector_decodes_to_a_valid_plan(seed: int) -> None:
    """Random keys never break a hard constraint (no repair step needed)."""
    dec = _decoder(40, seed)
    d = dec.decode(np.random.default_rng(seed).random(dec.size))
    assert validate(dec.instance, d.solution, allow_unassigned=True).is_valid


def test_mixing_gene_zero_keeps_strict_stop_order() -> None:
    """With the stop-mixing gene at 0, later stops are always offered to the packer first."""
    dec = _decoder(30, 1)
    keys = np.random.default_rng(0).random(dec.size)
    keys[-1] = 0.0
    stops = [dec.cargos[i].stop for i in dec.order(keys)]
    assert stops == sorted(stops, reverse=True)


def test_mixing_gene_one_can_interleave_stops() -> None:
    """With the stop-mixing gene at 1, the order may leave the strict stop sequence."""
    dec = _decoder(30, 1)
    keys = np.random.default_rng(0).random(dec.size)
    keys[-1] = 1.0
    stops = [dec.cargos[i].stop for i in dec.order(keys)]
    assert stops != sorted(stops, reverse=True)


def test_brkga_never_worse_than_its_seed_and_respects_budget() -> None:
    """Elitism: the best z is at most the heuristic's; evaluations stay within budget."""
    dec = _decoder(30, 2)
    z0 = dec.decode(heuristic_keys(dec.cargos)).z
    dec.evaluations = 0
    r = brkga(dec, seed=0, params=BRKGAParams(pop_size=10, max_evals=40))
    assert r.best.z <= z0 + 1e-9
    assert r.evaluations == dec.evaluations <= 40
    assert [z for _, z in r.history] == sorted((z for _, z in r.history), reverse=True)


def test_brkga_is_reproducible() -> None:
    """Same seed and budget give the same result."""
    a = brkga(_decoder(25, 4), seed=7, params=BRKGAParams(pop_size=8, max_evals=24))
    b = brkga(_decoder(25, 4), seed=7, params=BRKGAParams(pop_size=8, max_evals=24))
    assert a.best.z == b.best.z and np.array_equal(a.best_keys, b.best_keys)


def test_brkga_improves_a_small_instance() -> None:
    """On this instance (measured) BRKGA finds a strictly better plan than the heuristic."""
    dec = _decoder(30, 1)
    z0 = dec.decode(heuristic_keys(dec.cargos)).z
    r = brkga(dec, seed=0, params=BRKGAParams(max_evals=120))
    assert r.best.z < z0 - 1


def test_brkga_rejects_impossible_population_split() -> None:
    """Elite + mutants must leave room for offspring."""
    with pytest.raises(ValueError):
        brkga(_decoder(10, 0), params=BRKGAParams(pop_size=2))


def test_solve_brkga_is_valid_complete_and_not_worse() -> None:
    """End to end: solve(..., "brkga") is valid, complete and at least as good as EP."""
    inst = generate_instance(n_cargos=40, seed=5)
    ep = solve(inst, "extreme_points")
    ga = solve(inst, "brkga", max_evals=60)
    assert validate(inst, ga).is_valid and not ga.unassigned
    z = lambda s: evaluate(inst, compute_kpis(inst, s)).total  # noqa: E731
    assert z(ga) <= z(ep) + 1e-9
    assert ga.algorithm == "brkga" and ga.meta["search_log"]
