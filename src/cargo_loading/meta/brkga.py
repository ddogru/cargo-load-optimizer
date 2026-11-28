"""Biased Random-Key Genetic Algorithm (BRKGA).

Gonçalves & Resende (2011, 2013). A population of key vectors evolves; every vector is
turned into a loading plan by the shared decoder (`meta.decoder`), so the GA itself knows
nothing about boxes – it only sees vectors and their objective values.

One generation:

1. Sort the population by objective Z (lower is better).
2. **Elite** (best `elite_frac`): copied unchanged to the next generation (elitism – the
   best solution can never get lost).
3. **Mutants** (`mutant_frac`): brand-new random vectors, to keep diversity and avoid
   premature convergence.
4. **Offspring** (the rest): one parent from the elite, one from the non-elite; each gene
   is taken from the elite parent with probability `rho` (> 0.5, the "bias"), otherwise
   from the other parent (parameterised uniform crossover).

Why BRKGA here: with random keys every child decodes to a valid plan, so no repair
operator is needed; it is the standard metaheuristic wrapper around Extreme-Points-style
decoders in the 3D packing literature; and it has few parameters with well-tested
defaults (elite 10–25 %, mutants 10–30 %, rho ≈ 0.7).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from .decoder import Decoded, Decoder, heuristic_keys


@dataclass
class BRKGAParams:
    pop_size: int = 30
    elite_frac: float = 0.2
    mutant_frac: float = 0.15
    rho: float = 0.7  # probability of inheriting a gene from the elite parent
    max_evals: int = 500  # decoder calls: the primary, reproducible budget
    time_limit: float | None = None  # optional wall-clock safety stop (seconds)


@dataclass
class BRKGAResult:
    best_keys: np.ndarray
    best: Decoded
    evaluations: int
    generations: int
    history: list[tuple[int, float]] = field(default_factory=list)  # (evaluation, best z)


def brkga(
    decoder: Decoder,
    *,
    seed: int = 0,
    params: BRKGAParams | None = None,
    init_keys: np.ndarray | None = None,
) -> BRKGAResult:
    """Run BRKGA on `decoder` and return the best plan found.

    The initial population contains `init_keys` (default: the chromosome of the greedy
    heuristic), so the result is never worse than the heuristic on the same fleet.
    """
    p = params or BRKGAParams()
    rng = np.random.default_rng(seed)
    n_elite = max(1, round(p.elite_frac * p.pop_size))
    n_mut = max(1, round(p.mutant_frac * p.pop_size))
    n_off = p.pop_size - n_elite - n_mut
    if n_off < 1:
        raise ValueError("pop_size too small for the elite and mutant fractions")
    start = time.perf_counter()
    evals = 0
    history: list[tuple[int, float]] = []
    best: tuple[float, np.ndarray, Decoded] | None = None

    def out_of_budget() -> bool:
        if evals >= p.max_evals:
            return True
        return p.time_limit is not None and time.perf_counter() - start >= p.time_limit

    def evaluate(keys: np.ndarray) -> float:
        nonlocal evals, best
        d = decoder.decode(keys)
        evals += 1
        if best is None or d.z < best[0] - 1e-9:
            best = (d.z, keys.copy(), d)
            history.append((evals, d.z))
        return d.z

    seed_keys = heuristic_keys(decoder.cargos) if init_keys is None else init_keys
    pop = [seed_keys.copy()] + [rng.random(decoder.size) for _ in range(p.pop_size - 1)]
    fit: list[float] = []
    for keys in pop:
        if out_of_budget():
            break
        fit.append(evaluate(keys))
    pop = pop[: len(fit)]

    generations = 0
    while not out_of_budget() and len(pop) == p.pop_size:
        order = np.argsort(fit, kind="stable")
        pop = [pop[i] for i in order]
        fit = [fit[i] for i in order]
        elite, rest = pop[:n_elite], pop[n_elite:]
        children = [rng.random(decoder.size) for _ in range(n_mut)]
        for _ in range(n_off):
            a = elite[rng.integers(len(elite))]
            b = rest[rng.integers(len(rest))]
            children.append(np.where(rng.random(decoder.size) < p.rho, a, b))
        new_fit = []
        for keys in children:
            if out_of_budget():
                break
            new_fit.append(evaluate(keys))
        pop = elite + children[: len(new_fit)]
        fit = fit[:n_elite] + new_fit
        generations += 1

    assert best is not None
    return BRKGAResult(best[1], best[2], evals, generations, history)
