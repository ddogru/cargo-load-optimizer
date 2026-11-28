"""Draw the result figures of the Phase 7 experiments as static PNGs for the README.

Reads the CSV files written by scripts/run_experiments.py and writes one PNG per
experiment. A figure whose CSV is missing is skipped with a note. Output is
deterministic (no timestamps in the PNG metadata), so unchanged data gives
byte-identical files. Usage:

    python scripts/make_figures.py          # results/experiments -> docs/img/results
    python scripts/make_figures.py --in other/dir --out /tmp/figs

Figures:

* main_objective.png            E1  mean monetised objective z per method, one panel per level
* main_rehandling_vehicles.png  E1  mean rehandling and mean vehicles per method and level
* convergence.png               E2  best z vs evaluation (first fleet only), one panel per seed
* sensitivity.png               E3  volume utilisation and trip cost vs one parameter at a time
* soft_strategies.png           E4  z, trip cost, rehandling per soft strategy and soft share
* objective_design.png          E5  BRKGA with the simple vs the monetised objective
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from statistics import mean

import matplotlib

matplotlib.use("Agg")  # file output only, no display needed

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.axes import Axes  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.ticker import FuncFormatter, MaxNLocator  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------ style tokens
# Reference palette of the dataviz method (light mode). Categorical slots are used
# in fixed order; the first four pass the adjacent-pair CVD check, the first three
# also pass all-pairs. Aqua and yellow sit below 3:1 contrast on the surface, so
# every coloured mark is also named in text (tick label or legend).
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
BASELINE = "#c3c2b7"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]  # blue, orange, aqua, yellow

METHODS = ["first_fit", "extreme_points", "brkga", "sa"]  # fixed order (E1)
METHOD_LABEL = {
    "first_fit": "First Fit",
    "extreme_points": "Extreme Pts",
    "brkga": "BRKGA",
    "sa": "SA",
}
METHOD_COLOR = dict(zip(METHODS, SERIES, strict=True))
LEVELS = ["easy", "medium", "hard"]  # preferred order; unknown levels follow
STRATEGY_LABEL = {"individual": "A\nindividual", "zone": "B\nzone", "virtual": "C\nvirtual"}
MODE_LABEL = {"simple": "simple", "monetized": "monetised"}

WIDTH_IN = 6.0  # 6 in x 150 dpi = 900 px, the README column width
DPI = 150

plt.rcParams.update(
    {
        "font.size": 8,
        "axes.titlesize": 8.5,
        "axes.labelsize": 8,
        "xtick.labelsize": 7.5,
        "ytick.labelsize": 7.5,
        "legend.fontsize": 7.5,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "text.color": INK,
        "axes.labelcolor": INK_2,
        "axes.edgecolor": BASELINE,
        "axes.titlecolor": INK,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "legend.frameon": False,
        "svg.hashsalt": "cargo",  # irrelevant for PNG, keeps any SVG export stable too
    }
)

# ------------------------------------------------------------------------ data


def read_csv(path: Path) -> list[dict[str, str]] | None:
    if not path.exists():
        print(f"skip {path.name}: not found in {path.parent}")
        return None
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        print(f"skip {path.name}: no rows")
        return None
    return rows


def num(row: dict[str, str], key: str) -> float:
    return float(row[key])


def ordered(values: Iterable[str], preferred: list[str]) -> list[str]:
    """Distinct values, those in `preferred` first in that order, the rest as seen."""
    seen = list(dict.fromkeys(values))
    return [v for v in preferred if v in seen] + [v for v in seen if v not in preferred]


def group(rows: list[dict[str, str]], *keys: str) -> dict[tuple[str, ...], list[dict[str, str]]]:
    out: dict[tuple[str, ...], list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        out[tuple(r[k] for k in keys)].append(r)
    return out


def validity_note(rows: list[dict[str, str]]) -> str:
    bad = sum(1 for r in rows if r.get("valid") == "False")
    return "All plans valid" if bad == 0 else f"{bad} of {len(rows)} plans INVALID"


def seeds_of(rows: list[dict[str, str]]) -> int:
    return len({r["seed"] for r in rows})


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


# ----------------------------------------------------------------------- marks

tl_fmt = FuncFormatter(lambda v, _: f"{v:,.0f}")
pct_fmt = FuncFormatter(lambda v, _: f"{v:.0f}")


def fmt_value(v: float) -> str:
    """Short label for a column cap: 12.7k, 4,479, 51.2, 3.4, 0.27."""
    if abs(v) >= 10_000:
        return f"{v / 1000:.1f}k"
    if abs(v) >= 100:
        return f"{v:,.0f}"
    if abs(v) >= 10:
        return f"{v:.1f}".rstrip("0").rstrip(".")
    return f"{v:.2f}".rstrip("0").rstrip(".")


def bars_with_seeds(
    ax: Axes,
    labels: list[str],
    groups: list[list[float]],
    colors: list[str],
    *,
    value_labels: bool = True,
    integer: bool = False,
) -> None:
    """Column per group at the mean, plus one dot per seed, plus the mean on the cap."""
    xs = range(len(groups))
    means = [mean(g) if g else 0.0 for g in groups]
    ax.bar(xs, means, width=0.6, color=colors, linewidth=0, zorder=2)
    top = max((max(g) for g in groups if g), default=0.0)
    for x, g, m in zip(xs, groups, means, strict=True):
        if not g:
            continue
        k = len(g)
        offs = [(i - (k - 1) / 2) * min(0.08, 0.36 / max(k - 1, 1)) for i in range(k)]
        ax.scatter(
            [x + o for o in offs],
            g,
            s=16,
            color=INK,
            alpha=0.75,
            edgecolors=SURFACE,
            linewidths=1.0,
            zorder=3,
        )
        if value_labels:
            y = max(max(g), m)
            ax.annotate(
                fmt_value(m),
                (x, y),
                xytext=(0, 4),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=7,
                color=INK,
            )
    ax.set_xticks(list(xs), labels)
    ax.tick_params(axis="x", length=0)
    ax.set_xlim(-0.6, len(groups) - 0.4)
    ax.set_ylim(0, top * 1.18 if top > 0 else 1)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=4 if integer else 5, integer=integer))


def finish(fig: Figure, title: str, caption: str, out: Path, *, top: float = 0.86) -> None:
    fig.suptitle(title, x=0.01, y=0.985, ha="left", va="top", fontsize=10, weight="bold")
    fig.text(0.01, 0.01, caption, ha="left", va="bottom", fontsize=6.5, color=INK_2, wrap=True)
    fig.subplots_adjust(top=top)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=DPI, metadata={"Software": None})
    plt.close(fig)
    print(f"wrote {out}")


def source(name: str) -> str:
    return f"source: results/experiments/{name}.csv"


# --------------------------------------------------------------------- figures


def fig_main_objective(rows: list[dict[str, str]], out: Path) -> None:
    levels = ordered((r["level"] for r in rows), LEVELS)
    methods = ordered((r["method"] for r in rows), METHODS)
    by = group(rows, "level", "method")
    fig, axes = plt.subplots(1, len(levels), figsize=(WIDTH_IN, 2.9), squeeze=False)
    for ax, lv in zip(axes[0], levels, strict=True):
        n_parcels = sorted({int(r["n_parcels"]) for r in rows if r["level"] == lv})
        bars_with_seeds(
            ax,
            [METHOD_LABEL.get(m, m) for m in methods],
            [[num(r, "z") for r in by[(lv, m)]] for m in methods],
            [METHOD_COLOR.get(m, MUTED) for m in methods],
        )
        span = f"{n_parcels[0]}" if len(n_parcels) == 1 else f"{n_parcels[0]}–{n_parcels[-1]}"
        ax.set_title(f"{lv} ({span} parcels)", loc="left")
        ax.yaxis.set_major_formatter(tl_fmt)
        ax.tick_params(axis="x", labelrotation=30)
        for t in ax.get_xticklabels():
            t.set_ha("right")
            t.set_rotation_mode("anchor")
    axes[0][0].set_ylabel("monetised objective z (TL)")
    n = ", ".join(f"{lv} {seeds_of([r for r in rows if r['level'] == lv])}" for lv in levels)
    evals = sorted({r["evals"] for r in rows if r["method"] in ("brkga", "sa")})
    cap = (
        f"Column = mean over seeds, dot = one seed (seeds: {n}). Lower is better; "
        f"each level has its own y-scale. BRKGA/SA budget {'/'.join(evals)} evaluations. "
        f"{validity_note(rows)}. {source('main')}"
    )
    fig.subplots_adjust(left=0.1, right=0.99, bottom=0.28, wspace=0.35)
    finish(fig, "E1 · Monetised objective z by method and difficulty level", cap, out, top=0.84)


def fig_main_rehandling_vehicles(rows: list[dict[str, str]], out: Path) -> None:
    levels = ordered((r["level"] for r in rows), LEVELS)
    methods = ordered((r["method"] for r in rows), METHODS)
    by = group(rows, "level", "method")
    metrics = [("rehandling", "rehandling (count)"), ("vehicles", "vehicles used (count)")]
    fig, axes = plt.subplots(
        len(metrics), len(levels), figsize=(WIDTH_IN, 4.9), squeeze=False, sharex=True
    )
    for i, (key, ylabel) in enumerate(metrics):
        for j, lv in enumerate(levels):
            ax = axes[i][j]
            bars_with_seeds(
                ax,
                [METHOD_LABEL.get(m, m) for m in methods],
                [[num(r, key) for r in by[(lv, m)]] for m in methods],
                [METHOD_COLOR.get(m, MUTED) for m in methods],
                integer=True,
            )
            ax.yaxis.set_major_formatter(tl_fmt)
            if i == 0:
                ax.set_title(lv, loc="left")
            if j == 0:
                ax.set_ylabel(ylabel)
    for ax in axes[-1]:
        ax.tick_params(axis="x", labelrotation=30)
        for t in ax.get_xticklabels():
            t.set_ha("right")
            t.set_rotation_mode("anchor")
    n = ", ".join(f"{lv} {seeds_of([r for r in rows if r['level'] == lv])}" for lv in levels)
    cap = (
        f"Column = mean over seeds, dot = one seed (seeds: {n}). Lower is better; "
        f"each panel has its own y-scale. Rehandling = moves of later-stop parcels that block "
        f"an unload, summed over the route. {validity_note(rows)}. {source('main')}"
    )
    fig.subplots_adjust(left=0.1, right=0.99, bottom=0.2, wspace=0.35, hspace=0.3)
    finish(fig, "E1 · Rehandling and vehicles used by method and level", cap, out, top=0.89)


def fig_convergence(rows: list[dict[str, str]], out: Path) -> None:
    rows = [r for r in rows if int(r["phase"]) == 0]
    if not rows:
        print("skip convergence.png: no phase-0 rows")
        return
    seeds = sorted({r["seed"] for r in rows}, key=int)
    methods = ordered((r["method"] for r in rows), METHODS)
    by = group(rows, "seed", "method")
    level = "/".join(ordered((r["level"] for r in rows), LEVELS))
    fig, axes = plt.subplots(1, len(seeds), figsize=(WIDTH_IN, 2.9), squeeze=False)
    for ax, s in zip(axes[0], seeds, strict=True):
        starts: list[float] = []
        fleet = ""
        for m in methods:
            pts = sorted((int(r["evaluation"]), num(r, "best_z")) for r in by[(s, m)])
            if not pts:
                continue
            fleet = by[(s, m)][0]["fleet"]
            budget = int(by[(s, m)][0]["budget"])
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if budget > xs[-1]:  # best-so-far stays flat until the budget is spent
                xs.append(budget)
                ys.append(ys[-1])
            ax.step(xs, ys, where="post", color=METHOD_COLOR.get(m, MUTED), lw=2,
                    label=METHOD_LABEL.get(m, m), zorder=2)  # fmt: skip
            ax.plot(xs[-1], ys[-1], "o", ms=5, color=METHOD_COLOR.get(m, MUTED),
                    mec=SURFACE, mew=1.5, zorder=3)  # fmt: skip
            starts.append(pts[0][1])
        if starts:
            z0 = max(starts)
            ax.plot(1, z0, "o", ms=6, color=INK, mec=SURFACE, mew=1.5, zorder=4)
            same = max(starts) - min(starts) < 0.005
            text = f"greedy start (Extreme Points): {z0:,.0f} TL" if same else "greedy starts"
            ax.annotate(
                text,
                (1, z0),
                xytext=(6, 5),
                textcoords="offset points",
                ha="left",
                va="bottom",
                fontsize=7,
                color=INK_2,
            )
            lo, hi = ax.get_ylim()
            ax.set_ylim(lo, hi + 0.15 * (hi - lo))
        ax.set_title(f"seed {s} · first fleet {fleet}", loc="left")
        ax.set_xlabel("evaluation (decoder calls)")
        ax.yaxis.set_major_formatter(tl_fmt)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.grid(axis="x", visible=False)
    axes[0][0].set_ylabel("best z so far (TL)")
    axes[0][0].legend(loc="lower left", handlelength=1.6)
    budgets = sorted({r["budget"] for r in rows}, key=int)
    cap = (
        f"{level} instances, {plural(len(seeds), 'seed')}, phase 0 only (first fleet). "
        f"Evaluation 1 is the greedy Extreme Points plan; lines are best-so-far step "
        f"functions up to the phase budget ({'/'.join(budgets)} evaluations). "
        f"y-axes are not zero-based. {source('convergence')}"
    )
    fig.subplots_adjust(left=0.12, right=0.99, bottom=0.3, wspace=0.3)
    finish(fig, "E2 · Convergence of BRKGA and SA (best monetised z)", cap, out, top=0.84)


SENS_PARAMS = [
    ("fragile_ratio", "fragile share (%)"),
    ("soft_ratio", "soft share (%)"),
    ("support_ratio", "min. support ratio (%)"),
    ("load_model", "load model"),
]


def fig_sensitivity(rows: list[dict[str, str]], out: Path) -> None:
    params = [(p, lab) for p, lab in SENS_PARAMS if any(r["param"] == p for r in rows)]
    params += [(p, p) for p in ordered((r["param"] for r in rows), []) if p not in dict(params)]
    metrics: list[tuple[str, str, Callable[[float], float]]] = [
        ("volume_util", "volume utilisation (%)", lambda v: 100 * v),
        ("cost", "trip cost (TL)", lambda v: v),
    ]
    level = "/".join(ordered((r["level"] for r in rows), LEVELS))
    fig, axes = plt.subplots(
        len(metrics), len(params), figsize=(WIDTH_IN, 4.4), squeeze=False, sharey="row"
    )
    for j, (p, xlabel) in enumerate(params):
        prow = [r for r in rows if r["param"] == p]
        values = list(dict.fromkeys(r["value"] for r in prow))
        try:
            keys = sorted(values, key=float)
            xpos = {v: 100 * float(v) for v in keys}
            categorical = False
        except ValueError:
            keys, categorical = values, True
            xpos = {v: float(i) for i, v in enumerate(keys)}
        by = group(prow, "value")
        for i, (key, ylabel, tf) in enumerate(metrics):
            ax = axes[i][j]
            xs = [xpos[v] for v in keys]
            ms = [mean(tf(num(r, key)) for r in by[(v,)]) for v in keys]
            step = (max(xs) - min(xs)) / max(len(xs) - 1, 1) if len(xs) > 1 else 1.0
            for v in keys:
                g = [tf(num(r, key)) for r in by[(v,)]]
                k = len(g)
                offs = [(t - (k - 1) / 2) * 0.05 * step for t in range(k)]
                ax.scatter([xpos[v] + o for o in offs], g, s=12, color=MUTED, alpha=0.8,
                           edgecolors=SURFACE, linewidths=0.8, zorder=2)  # fmt: skip
            if categorical:
                ax.scatter(xs, ms, s=70, marker="_", color=SERIES[0], linewidths=2.5, zorder=3)
                ax.set_xticks(xs, keys)
                ax.set_xlim(-0.6, len(xs) - 0.4)
            else:
                ax.plot(xs, ms, color=SERIES[0], lw=2, zorder=3)
                ax.plot(xs, ms, "o", ms=5, color=SERIES[0], mec=SURFACE, mew=1.5, zorder=4)
                ax.set_xticks(xs, [f"{x:g}" for x in xs])
                ax.set_xlim(min(xs) - 0.5 * step, max(xs) + 0.5 * step)
            ax.grid(axis="x", visible=False)
            ax.yaxis.set_major_formatter(pct_fmt if key == "volume_util" else tl_fmt)
            if j == 0:
                ax.set_ylabel(ylabel)
            if i == len(metrics) - 1:
                ax.set_xlabel(xlabel)
            ax.tick_params(axis="y", labelleft=(j == 0))
    for row in axes:  # rows share y; zero-based with headroom above the highest dot
        hi = row[0].get_ylim()[1]
        row[0].set_ylim(0, hi * 1.08)
    ns = plural(seeds_of(rows), "seed")
    cap = (
        f"Extreme Points on {level} instances; one parameter varied at a time, the others at "
        f"their defaults. Blue = mean over {ns}, gray dots = single seeds. "
        f"{validity_note(rows)}. {source('sensitivity')}"
    )
    fig.subplots_adjust(left=0.11, right=0.99, bottom=0.18, wspace=0.12, hspace=0.25)
    finish(fig, "E3 · Sensitivity of utilisation and trip cost to instance parameters", cap, out,
           top=0.9)  # fmt: skip


def fig_soft(rows: list[dict[str, str]], out: Path) -> None:
    ratios = sorted({r["soft_ratio"] for r in rows}, key=float)
    strategies = ordered((r["strategy"] for r in rows), list(STRATEGY_LABEL))
    colors = [SERIES[i % len(SERIES)] for i in range(len(strategies))]
    by = group(rows, "soft_ratio", "strategy")
    metrics = [
        ("z", "z (TL)"),
        ("cost", "trip cost (TL)"),
        ("rehandling", "rehandling (count)"),
    ]
    level = "/".join(ordered((r["level"] for r in rows), LEVELS))
    fig, axes = plt.subplots(
        len(metrics), len(ratios), figsize=(WIDTH_IN, 5.6), squeeze=False, sharey="row",
        sharex=True,
    )  # fmt: skip
    for i, (key, ylabel) in enumerate(metrics):
        for j, sr in enumerate(ratios):
            ax = axes[i][j]
            bars_with_seeds(
                ax,
                [STRATEGY_LABEL.get(s, s) for s in strategies],
                [[num(r, key) for r in by[(sr, s)]] for s in strategies],
                colors,
                integer=key == "rehandling",
            )
            ax.yaxis.set_major_formatter(tl_fmt)
            if i == 0:
                ax.set_title(f"soft share {100 * float(sr):g} %", loc="left")
            if j == 0:
                ax.set_ylabel(ylabel)
            ax.tick_params(axis="y", labelleft=(j == 0))
    for i in range(len(metrics)):  # shared row: rescale to the row's tallest dot
        top = max(num(r, metrics[i][0]) for r in rows)
        for ax in axes[i]:
            ax.set_ylim(0, top * 1.22 if top > 0 else 1)
    ns = plural(seeds_of(rows), "seed")
    cap = (
        f"Extreme Points on {level} instances. Column = mean over {ns}, dot = one seed; "
        f"rows share a y-scale. Lower is better. {validity_note(rows)}. {source('soft')}"
    )
    fig.subplots_adjust(left=0.12, right=0.99, bottom=0.12, wspace=0.08, hspace=0.25)
    finish(fig, "E4 · Soft-parcel strategies A / B / C at several soft shares", cap, out,
           top=0.91)  # fmt: skip


def fig_objective(rows: list[dict[str, str]], out: Path) -> None:
    modes = ordered((r["mode"] for r in rows), list(MODE_LABEL))
    colors = [SERIES[i % len(SERIES)] for i in range(len(modes))]
    by = group(rows, "mode")
    metrics = [
        ("z", "monetised z (TL)"),
        ("cost", "trip cost (TL)"),
        ("unassigned", "unassigned (count)"),
        ("rehandling", "rehandling (count)"),
        ("cog_dev", "CoG deviation D (–)"),
        ("vehicles", "vehicles used (count)"),
    ]
    level = "/".join(ordered((r["level"] for r in rows), LEVELS))
    ncols = 3
    nrows = -(-len(metrics) // ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(WIDTH_IN, 2.3 * nrows + 0.8), squeeze=False)
    flat = [ax for row in axes for ax in row]
    for ax, (key, title) in zip(flat, metrics, strict=False):
        bars_with_seeds(
            ax,
            [MODE_LABEL.get(m, m) for m in modes],
            [[num(r, key) for r in by[(m,)]] for m in modes],
            colors,
            integer=key in ("rehandling", "unassigned", "vehicles"),
        )
        ax.set_title(title, loc="left")
        if key == "cog_dev":
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}"))
        else:
            ax.yaxis.set_major_formatter(tl_fmt)
    for ax in flat[len(metrics) :]:
        ax.set_visible(False)
    ns = plural(seeds_of(rows), "seed")
    evals = "/".join(sorted({r["evals"] for r in rows}, key=int))
    cap = (
        f"BRKGA ({evals} evaluations) on {level} instances, optimising either objective; every "
        f"plan is then scored on all KPIs. Column = mean over {ns}, dot = one seed; each "
        f"panel has its own y-scale. Lower is better. {validity_note(rows)}. {source('objective')}"
    )
    fig.subplots_adjust(left=0.09, right=0.99, bottom=0.15, wspace=0.4, hspace=0.45)
    finish(fig, "E5 · Simple vs monetised objective: KPIs of the resulting plans", cap, out,
           top=0.88)  # fmt: skip


# ------------------------------------------------------------------------ main

FIGURES: list[tuple[str, str, Callable[[list[dict[str, str]], Path], None]]] = [
    ("main", "main_objective.png", fig_main_objective),
    ("main", "main_rehandling_vehicles.png", fig_main_rehandling_vehicles),
    ("convergence", "convergence.png", fig_convergence),
    ("sensitivity", "sensitivity.png", fig_sensitivity),
    ("soft", "soft_strategies.png", fig_soft),
    ("objective", "objective_design.png", fig_objective),
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--in", dest="inp", type=Path, default=ROOT / "results" / "experiments")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "img" / "results")
    args = ap.parse_args()
    cache: dict[str, list[dict[str, str]] | None] = {}
    for name, png, draw in FIGURES:
        if name not in cache:
            cache[name] = read_csv(args.inp / f"{name}.csv")
        rows = cache[name]
        if rows is None:
            print(f"skip {png}")
            continue
        draw(rows, args.out / png)


if __name__ == "__main__":
    main()
