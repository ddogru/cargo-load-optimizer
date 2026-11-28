"""Command-line demo: generate (or load) an instance, solve it, validate, print KPIs.

Examples
--------
    python run_demo.py                              # 60 parcels, 5 stops, seed 42
    python run_demo.py --n 150 --vehicle V1         # force panel vans
    python run_demo.py --n 150 --soft virtual       # soft-parcel strategy (C)
    python run_demo.py --level hard --seed 1       # difficulty level easy/medium/hard
    python run_demo.py --instance my.json --html plan.html
"""

from __future__ import annotations

import argparse
from pathlib import Path

from cargo_loading import compute_kpis, evaluate, generate_instance, load_config, validate
from cargo_loading.generator import generate_level
from cargo_loading.packing.soft import SOFT_STRATEGIES
from cargo_loading.schemas import load_instance
from cargo_loading.solver import METHODS, solve


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--instance", type=Path, help="instance JSON (otherwise a synthetic one)")
    ap.add_argument("--level", choices=["easy", "medium", "hard"], help="difficulty level")
    ap.add_argument("--load-model", default="weight", choices=["weight", "area"])
    ap.add_argument("--n", type=int, default=60, help="number of parcels (synthetic)")
    ap.add_argument("--stops", type=int, default=5, help="number of stops (synthetic)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument(
        "--vehicle", help="vehicle type id to use (default: choose the fleet automatically)"
    )
    ap.add_argument(
        "--methods",
        nargs="+",
        default=["first_fit", "extreme_points"],
        choices=METHODS,
        help="brkga / sa are slower (seconds to minutes)",
    )
    ap.add_argument("--evals", type=int, default=300, help="decoder calls for brkga / sa")
    ap.add_argument("--support", type=float, default=0.8, help="minimum supported base share")
    ap.add_argument(
        "--soft",
        default="individual",
        choices=SOFT_STRATEGIES,
        help="soft-parcel strategy for extreme_points",
    )
    ap.add_argument("--html", type=Path, help="write a Plotly 3D view of the last method")
    ap.add_argument("--out", type=Path, help="write the last solution as JSON")
    args = ap.parse_args()

    if args.instance:
        inst = load_instance(args.instance)
    elif args.level:
        inst = generate_level(args.level, args.seed, load_model=args.load_model)
    else:
        inst = generate_instance(n_cargos=args.n, n_stops=args.stops, seed=args.seed)
    print(
        f"Instance {inst.name}: {len(inst.cargos)} parcels, {inst.total_volume():.2f} m3, "
        f"{inst.total_weight():.0f} kg, {inst.num_stops} stops"
    )
    cfg = load_config()

    header = (
        f"{'method':16s} {'valid':6s} {'veh':>3s} {'vol%':>5s} {'kg%':>5s} {'rehand':>6s} "
        f"{'CoG D':>5s} {'unass':>5s} {'Z (TL)':>9s} {'time s':>6s}"
    )
    print(header)
    print("-" * len(header))
    sol = None
    for m in args.methods:
        sol = solve(
            inst,
            m,
            vehicle_id=args.vehicle,
            support_ratio=args.support,
            seed=args.seed,
            soft_strategy=args.soft,
            max_evals=args.evals,
        )
        rep = validate(inst, sol, support_ratio=args.support, allow_unassigned=True)
        k = compute_kpis(inst, sol)
        z = evaluate(inst, k, cfg).total
        print(
            f"{m:16s} {'yes' if rep.is_valid else 'NO':6s} {k.n_vehicles:3d} "
            f"{100 * k.volume_utilization:5.1f} {100 * k.weight_utilization:5.1f} "
            f"{k.rehandling:6d} {k.cog_deviation:5.2f} {k.n_unassigned:5d} {z:9.0f} "
            f"{sol.runtime_s:6.2f}"
        )
        if not rep.is_valid:
            print("   violations:", rep.summary())
        for e in sol.meta.get("search_log", []):
            print(
                f"   search on {e['fleet']}: {e['evaluations']} evals, best Z={e['best_z']:.0f}"
                f"{'' if e['complete'] else ' (incomplete)'}"
            )
        for e in sol.meta.get("fleet_log", []):
            print(
                f"   fleet try {e['iteration']}: fill={e['fill']:.2f} {e['fleet']} "
                f"cost={e['cost']:.0f} loaded={100 * e['loaded_share']:.0f}% "
                f"{'OK' if e['success'] else 'retry'}"
            )

    if sol is not None and args.out:
        sol.to_json(args.out)
        print("solution written to", args.out)
    if sol is not None and args.html:
        from cargo_loading.viz import plot_load_plan, save_html

        save_html(plot_load_plan(inst, sol), args.html)
        print("3D view written to", args.html)


if __name__ == "__main__":
    main()
