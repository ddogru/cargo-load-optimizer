"""Simulated annealing (SA) over the random-key representation of `decoder.py`.

SA is a single-solution local search that sometimes accepts a *worse* neighbour so it
can climb out of local optima (Kirkpatrick, Gelatt & Vecchi 1983):

1. Start from a key vector (by default the one that reproduces the greedy heuristic).
2. Repeatedly change it a little (a *neighbourhood move*), decode it, and compare the
   monetised objective Z (in TL, lower is better) with the current one.
3. Always accept an improvement; accept a worsening of Δ TL with probability
   `exp(-Δ / T)` (Metropolis rule). The *temperature* T starts high – many bad moves
   accepted, broad exploration – and shrinks geometrically, so the search gradually
   turns into pure hill climbing.
4. Remember the best plan ever seen and return it.

Why SA next to BRKGA? Both use the same decoder, so they are directly comparable: BRKGA
explores with a population, SA with one solution and very cheap steps. With a budget of
a few hundred decoder calls SA spends every call on a neighbour of a good plan, which
is often the better use of a small budget.

Budget = number of decoder calls (`max_evals`), not seconds: the result then depends
only on the seed and the budget, never on how fast the machine is.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np

from .decoder import Decoded, Decoder, heuristic_keys

# Probabilities of the neighbourhood moves (swap, reinsert, rotate, mix).
# Swap and reinsert change the loading order, which matters most for the greedy
# packer; rotate is a cheaper, more local change.
MOVE_PROBS: dict[str, float] = {"swap": 0.35, "reinsert": 0.3, "rotate": 0.25, "mix": 0.1}


@dataclass
class SAParams:
    """Tuning knobs of the annealing schedule (defaults work without tuning)."""

    max_evals: int = 500  # decoder calls (primary budget -> reproducible)
    time_limit: float | None = None  # optional wall-clock safety stop, seconds
    t0: float | None = None  # initial temperature; None = calibrate from sample moves
    alpha: float | None = None  # geometric cooling factor; None = derived from t_end_ratio
    t_end_ratio: float = 1e-3  # final temperature as a fraction of t0
    calib_samples: int = 20  # random neighbours used to calibrate t0
    accept0: float = 0.5  # target acceptance prob. of an average worsening move at start


@dataclass
class SAResult:
    """Best plan found plus search statistics (for reports and convergence plots)."""

    best_keys: np.ndarray
    best: Decoded
    evaluations: int  # decoder calls made by this run (start + calibration + moves)
    history: list[tuple[int, float]] = field(default_factory=list)  # (evaluation, best z)
    accepted: int = 0  # moves accepted by the Metropolis rule (incl. improvements)
    improved: int = 0  # moves that improved the best-ever z


class Neighbourhood:
    """Generates neighbours of a key vector; knows which moves are meaningful.

    The decoder sorts parcels by `(-stop, order key)`, so only the *relative* order of
    keys inside one stop matters. Precomputing the useful index sets avoids wasting
    decoder calls on moves that cannot change the plan:

    * swap: only between two parcels of the same stop (with the mixing gene at 0 a
      cross-stop swap changes nothing),
    * rotate: only parcels that may rotate and are not square (otherwise both
      orientations are the same box footprint).
    """

    def __init__(self, decoder: Decoder) -> None:
        cargos = decoder.cargos
        self.n = decoder.n
        by_stop: dict[int, list[int]] = {}
        for i, c in enumerate(cargos):
            by_stop.setdefault(c.stop, []).append(i)
        # Stops with at least two parcels are the only ones where a swap does something.
        self.swap_groups: list[np.ndarray] = [
            np.array(ix) for ix in by_stop.values() if len(ix) >= 2
        ]
        self.rotatable: np.ndarray = np.array(
            [i for i, c in enumerate(cargos) if c.can_rotate and c.length != c.width],
            dtype=int,
        )
        moves = {
            "swap": bool(self.swap_groups),
            "reinsert": self.n >= 2,  # with one parcel the order is fixed
            "rotate": self.rotatable.size > 0,
            "mix": len(by_stop) >= 2,  # mixing stops needs at least two stops
        }
        names = [m for m, ok in moves.items() if ok]
        if not names:
            raise ValueError("no neighbourhood move can change this instance's plan")
        # Fall back to the remaining moves, renormalising their probabilities.
        p = np.array([MOVE_PROBS[m] for m in names])
        self.moves: list[str] = names
        self.probs: np.ndarray = p / p.sum()

    def swap(self, keys: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        """Exchange the order keys of two parcels of the same stop."""
        group = self.swap_groups[rng.integers(len(self.swap_groups))]
        i, j = rng.choice(group, size=2, replace=False)
        new = keys.copy()
        new[i], new[j] = keys[j], keys[i]
        return new

    def reinsert(self, keys: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        """Give one parcel a fresh random order key = move it elsewhere in its stop."""
        new = keys.copy()
        new[rng.integers(self.n)] = rng.random()
        return new

    def rotate(self, keys: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        """Re-draw the orientation key of one rotatable, non-square parcel."""
        new = keys.copy()
        new[self.n + rng.choice(self.rotatable)] = rng.random()
        return new

    def mix(self, keys: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        """Re-draw the global stop-mixing gene (how far parcels may leave their stop)."""
        new = keys.copy()
        new[2 * self.n] = rng.random()
        return new

    def __call__(self, keys: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        """A random neighbour: pick a move by `MOVE_PROBS`, then apply it."""
        move = self.moves[rng.choice(len(self.moves), p=self.probs)]
        return getattr(self, move)(keys, rng)


def simulated_annealing(
    decoder: Decoder,
    *,
    seed: int = 0,
    params: SAParams | None = None,
    init_keys: np.ndarray | None = None,
) -> SAResult:
    """Run SA on `decoder` and return the best plan ever seen.

    Starts from `init_keys` (default: the greedy heuristic's keys, so the result is
    never worse than the heuristic on this fleet). All randomness comes from one
    `numpy.random.default_rng(seed)`, so the same seed and `max_evals` give the same
    result (unless `time_limit` stops the run early).
    """
    p = params or SAParams()
    rng = np.random.default_rng(seed)
    neighbour = Neighbourhood(decoder)
    start_time = time.perf_counter()
    evals = 0

    def out_of_budget() -> bool:
        if evals >= p.max_evals:
            return True
        return p.time_limit is not None and time.perf_counter() - start_time >= p.time_limit

    cur_keys = (heuristic_keys(decoder.cargos) if init_keys is None else init_keys).copy()
    cur = decoder.decode(cur_keys)
    evals += 1
    best_keys, best = cur_keys, cur
    history = [(evals, best.z)]
    accepted = improved = 0

    def consider_best(keys: np.ndarray, d: Decoded) -> None:
        nonlocal best_keys, best, improved
        if d.z < best.z:
            best_keys, best = keys, d
            improved += 1
            history.append((evals, d.z))

    # --- Initial temperature -------------------------------------------------------
    # A fixed T0 in TL would be too hot for a small instance and too cold for a big
    # one. Instead we look at how much typical moves worsen the start and choose T0 so
    # that an average worsening is accepted with probability accept0:
    #   exp(-mean_Δ / T0) = accept0   <=>   T0 = -mean_Δ / ln(accept0).
    # The samples are real decodes, so they count towards the budget and can also
    # discover a new best plan.
    t = p.t0
    if t is None:
        worsenings: list[float] = []
        for _ in range(p.calib_samples):
            if out_of_budget():
                break
            keys = neighbour(cur_keys, rng)
            d = decoder.decode(keys)
            evals += 1
            consider_best(keys, d)
            if d.z > cur.z:
                worsenings.append(d.z - cur.z)
        if worsenings:
            t = -float(np.mean(worsenings)) / math.log(p.accept0)
        else:  # every sampled move was neutral or better: pick a small, scale-aware T0
            t = 0.01 * abs(cur.z) or 1.0

    # --- Cooling schedule ----------------------------------------------------------
    # Geometric cooling T <- alpha * T after every evaluation. If alpha is not given we
    # derive it so that T reaches t_end_ratio * T0 exactly when the budget runs out:
    #   alpha ** remaining = t_end_ratio.
    remaining = max(p.max_evals - evals, 1)
    alpha = p.alpha if p.alpha is not None else p.t_end_ratio ** (1.0 / remaining)

    # --- Main loop -----------------------------------------------------------------
    while not out_of_budget():
        keys = neighbour(cur_keys, rng)
        d = decoder.decode(keys)
        evals += 1
        delta = d.z - cur.z
        # Metropolis rule; delta <= 0 is always accepted (also lets SA drift across
        # plateaus of equal Z, which are common: many orders give the same plan cost).
        if delta <= 0 or rng.random() < math.exp(-delta / t):
            cur_keys, cur = keys, d
            accepted += 1
            consider_best(keys, d)
        t *= alpha

    return SAResult(
        best_keys=best_keys,
        best=best,
        evaluations=evals,
        history=history,
        accepted=accepted,
        improved=improved,
    )
