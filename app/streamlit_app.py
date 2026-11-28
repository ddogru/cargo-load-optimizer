"""Streamlit demo: load or generate an instance, solve it, inspect the plan.

Run:  streamlit run app/streamlit_app.py

The app contains no optimisation logic: it only calls the `cargo_loading` package
(generator, solver, validator, KPIs, objective, viz). Everything it shows can be
reproduced from Python with the same calls.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import streamlit as st

from cargo_loading.generator import LEVELS, generate_instance, generate_level
from cargo_loading.kpi import compute_kpis
from cargo_loading.models import Instance
from cargo_loading.objective import ObjectiveConfig, evaluate
from cargo_loading.packing.soft import SOFT_STRATEGIES
from cargo_loading.schemas import InstanceSchema
from cargo_loading.solution import Solution
from cargo_loading.solver import solve
from cargo_loading.validator import validate
from cargo_loading.viz import plot_load_plan

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = sorted((ROOT / "data" / "instances").glob("*.json"))

METHOD_LABELS = {
    "extreme_points": "Extreme Points (LIFO-aware heuristic)",
    "first_fit": "First-fit (random-order baseline)",
    "brkga": "BRKGA (genetic algorithm)",
    "sa": "Simulated annealing",
}
SOFT_LABELS = {
    "individual": "(A) individual",
    "zone": "(B) reserved top zone",
    "virtual": "(C) virtual enclosing box",
}

st.set_page_config(page_title="Cargo load optimizer", page_icon="📦", layout="wide")


# ------------------------------------------------------------------------ inputs


@st.cache_data(show_spinner=False)
def _level(level: str, seed: int, load_model: str) -> dict:
    return generate_level(level, seed, load_model=load_model).to_dict()


@st.cache_data(show_spinner=False)
def _custom(n: int, stops: int, fragile: float, soft: float, seed: int) -> dict:
    return generate_instance(
        n_cargos=n, n_stops=stops, fragile_ratio=fragile, soft_ratio=soft, seed=seed
    ).to_dict()


def instance_from_sidebar() -> Instance | None:
    st.sidebar.header("1 · Instance")
    source = st.sidebar.radio(
        "Source", ["Difficulty level", "Custom synthetic", "Example file", "Upload JSON"]
    )
    if source == "Difficulty level":
        level = st.sidebar.selectbox("Level", list(LEVELS), index=0)
        seed = st.sidebar.number_input("Seed", 0, 10_000, 0)
        load_model = st.sidebar.selectbox("Load-on-top model", ["weight", "area"])
        return Instance.from_dict(_level(level, int(seed), load_model))
    if source == "Custom synthetic":
        n = st.sidebar.slider("Parcels", 5, 300, 40)
        stops = st.sidebar.slider("Stops", 1, 10, 4)
        fragile = st.sidebar.slider("Fragile share", 0.0, 0.5, 0.15, 0.05)
        soft = st.sidebar.slider("Soft share", 0.0, 0.5, 0.10, 0.05)
        seed = st.sidebar.number_input("Seed", 0, 10_000, 42)
        return Instance.from_dict(_custom(n, stops, fragile, soft, int(seed)))
    if source == "Example file":
        if not EXAMPLES:
            st.sidebar.warning("No example files in data/instances/.")
            return None
        path = st.sidebar.selectbox("File", EXAMPLES, format_func=lambda p: p.name)
        return InstanceSchema.model_validate_json(path.read_text("utf-8")).to_model()
    upload = st.sidebar.file_uploader("Instance JSON", type="json")
    if upload is None:
        st.sidebar.caption("Format: docs/schemas/instance.schema.json")
        return None
    try:
        return InstanceSchema.model_validate_json(upload.getvalue()).to_model()
    except Exception as exc:  # show schema errors instead of crashing the app
        st.sidebar.error(f"Invalid instance: {exc}")
        return None


def settings_from_sidebar() -> dict:
    st.sidebar.header("2 · Method")
    method = st.sidebar.selectbox(
        "Algorithm", list(METHOD_LABELS), format_func=METHOD_LABELS.__getitem__
    )
    evals = 0
    if method in ("brkga", "sa"):
        evals = st.sidebar.slider(
            "Evaluations (decoder calls)",
            10,
            300,
            60,
            10,
            help=(
                "Budget of the metaheuristic. One evaluation takes ~0.01 s (40 parcels) "
                "to ~1.4 s (hard level)."
            ),
        )
    soft = st.sidebar.selectbox(
        "Soft-parcel strategy",
        list(SOFT_STRATEGIES),
        format_func=SOFT_LABELS.__getitem__,
        disabled=method == "first_fit",
    )
    support = st.sidebar.slider("Min. supported base share", 0.5, 1.0, 0.8, 0.05)
    seed = st.sidebar.number_input("Algorithm seed", 0, 10_000, 0)

    st.sidebar.header("3 · Objective (TL)")
    minutes = st.sidebar.number_input("Minutes per rehandling", 0.0, 60.0, 2.0, 0.5)
    per_min = st.sidebar.number_input("Labour + vehicle cost per minute", 0.0, 500.0, 10.0, 1.0)
    cog = st.sidebar.number_input("CoG penalty (share of cheapest trip)", 0.0, 2.0, 0.10, 0.05)
    cfg = ObjectiveConfig(
        minutes_per_rehandling=minutes, labour_cost_per_minute=per_min, cog_penalty_ratio=cog
    )
    return {
        "method": method,
        "max_evals": evals or 300,
        "soft_strategy": soft,
        "support_ratio": support,
        "seed": int(seed),
        "objective": cfg,
    }


# ------------------------------------------------------------------------ output


def show_instance(inst: Instance) -> None:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Parcels", len(inst.cargos))
    c2.metric("Stops", inst.num_stops)
    c3.metric("Volume", f"{inst.total_volume():.2f} m³")
    c4.metric("Weight", f"{inst.total_weight():.0f} kg")
    with st.expander("Parcels and fleet"):
        st.dataframe([asdict(c) | {"kind": c.kind.value} for c in inst.cargos], height=240)
        st.dataframe([asdict(v) for v in inst.vehicles])


def show_solution(inst: Instance, sol: Solution, settings: dict) -> None:
    report = validate(inst, sol, support_ratio=settings["support_ratio"], allow_unassigned=True)
    k = compute_kpis(inst, sol)
    z = evaluate(inst, k, settings["objective"])

    if report.is_valid:
        st.success("Validator: all hard constraints satisfied.")
    else:
        st.error(f"Validator found violations: {report.summary()}")
    if sol.unassigned:
        st.warning(f"{len(sol.unassigned)} parcel(s) could not be loaded: {sol.unassigned}")

    c = st.columns(6)
    c[0].metric("Vehicles", k.n_vehicles)
    c[1].metric("Trip cost", f"{k.total_cost:,.0f} TL")
    c[2].metric("Volume util.", f"{100 * k.volume_utilization:.1f} %")
    c[3].metric("Rehandling", k.rehandling)
    c[4].metric("CoG deviation", f"{k.cog_deviation:.2f}")
    c[5].metric("Runtime", f"{sol.runtime_s:.2f} s")

    st.markdown(
        f"**Objective Z = {z.total:,.0f} TL** = trip cost {z.cost:,.0f} + rehandling "
        f"{z.rehandling:,.0f} + CoG {z.cog:,.0f} + unassigned {z.unassigned:,.0f}"
    )

    uids = [lv.uid for lv in sol.loads]
    if uids:
        choice = st.selectbox("Vehicle to show", ["all vehicles", *uids])
        fig = plot_load_plan(inst, sol, None if choice == "all vehicles" else choice)
        fig.update_layout(height=620)
        st.plotly_chart(fig, use_container_width=True)
        st.caption(
            "Colour = delivery stop (stop 1 is unloaded first, nearest the door). "
            "Thick black outline = fragile, translucent dashed = soft. Click a stop in "
            "the legend to hide it."
        )

    with st.expander("Per-vehicle KPIs"):
        st.dataframe([asdict(v) for v in k.per_vehicle])
    if sol.meta.get("fleet_log"):
        with st.expander("Fleet selection loop"):
            st.dataframe(sol.meta["fleet_log"])
    if sol.meta.get("search_log"):
        with st.expander("Metaheuristic search"):
            st.dataframe(
                [{k_: v for k_, v in e.items() if k_ != "history"} for e in sol.meta["search_log"]]
            )
    if report.violations:
        with st.expander("Violations"):
            st.dataframe([asdict(v) | {"code": v.code.value} for v in report.violations])

    st.download_button(
        "Download plan (JSON)",
        json.dumps(sol.to_dict(), indent=2, ensure_ascii=False),
        file_name=f"{inst.name}_{sol.algorithm}.json",
        mime="application/json",
    )


# --------------------------------------------------------------------------- page

st.title("📦 Cargo load optimizer")
st.write(
    "Assigns parcels to vehicles and plans their 3D placement for a fixed delivery route. "
    "Parcels for earlier stops should sit near the rear door. "
    "[Problem definition](https://github.com/ddogru/cargo-load-optimizer/blob/main/docs/PROBLEM_DEFINITION.md)"
)

instance = instance_from_sidebar()
settings = settings_from_sidebar()

if instance is None:
    st.info("Choose or upload an instance in the sidebar.")
    st.stop()

show_instance(instance)
key = (instance.name, len(instance.cargos), json.dumps({**settings, "objective": None}))
if st.button("Solve", type="primary"):
    with st.spinner(f"Solving with {METHOD_LABELS[settings['method']]} …"):
        st.session_state["result"] = (
            key,
            solve(
                instance,
                settings["method"],
                support_ratio=settings["support_ratio"],
                seed=settings["seed"],
                soft_strategy=settings["soft_strategy"],
                max_evals=settings["max_evals"],
                objective=settings["objective"],
            ),
        )

result = st.session_state.get("result")
if result is not None and result[0] == key:
    show_solution(instance, result[1], settings)
elif result is not None:
    st.info("Settings or instance changed – press **Solve** again.")
