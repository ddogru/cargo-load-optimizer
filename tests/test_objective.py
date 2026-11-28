"""Tests for the objective function (docs/PROBLEM_DEFINITION.md, section 7)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cargo_loading.generator import generate_instance
from cargo_loading.kpi import KPIReport, compute_kpis
from cargo_loading.objective import ObjectiveBreakdown, ObjectiveConfig, evaluate, load_config
from cargo_loading.solution import Placement
from conftest import box, load, make_instance, make_solution, van

REPO_ROOT = Path(__file__).resolve().parents[1]


def fleet_instance():
    """Two vehicle types: cheapest costs 1000, most expensive 3000."""
    return make_instance([box("A")], [van("S", cost=1000), van("B", cost=3000)])


def kpis(cost=1000.0, rehandling=3, cog=0.2, unassigned=1) -> KPIReport:
    """A hand-made KPI report with the four objective inputs."""
    return KPIReport(
        n_vehicles=1,
        total_cost=cost,
        volume_utilization=0.5,
        weight_utilization=0.5,
        rehandling=rehandling,
        cog_deviation=cog,
        n_unassigned=unassigned,
        runtime_s=0.0,
        per_vehicle=[],
    )


# --------------------------------------------------------------------------- weights


def test_default_config_values() -> None:
    """ObjectiveConfig defaults match the documented defaults."""
    c = ObjectiveConfig()
    assert c.mode == "monetized"
    assert c.minutes_per_rehandling == 2.0
    assert c.labour_cost_per_minute == 10.0
    assert c.cog_penalty_ratio == pytest.approx(0.10)
    assert c.unassigned_penalty_ratio == 1.1
    assert (c.w_cost, c.w_rehandling, c.w_cog, c.w_unassigned) == (1.0, 1.0, 1.0, 1.0)


def test_alpha_default_is_20() -> None:
    """alpha = 2 min x 10 TL/min = 20 TL per rehandling."""
    assert ObjectiveConfig().alpha == pytest.approx(20.0)


def test_alpha_follows_its_inputs() -> None:
    """alpha = minutes_per_rehandling x labour_cost_per_minute."""
    c = ObjectiveConfig(minutes_per_rehandling=3.0, labour_cost_per_minute=5.0)
    assert c.alpha == pytest.approx(15.0)


def test_beta_is_ratio_of_cheapest_vehicle_cost() -> None:
    """beta = 0.10 x cost of the cheapest vehicle type."""
    assert ObjectiveConfig().beta(fleet_instance()) == pytest.approx(100.0)
    assert ObjectiveConfig(cog_penalty_ratio=0.5).beta(fleet_instance()) == pytest.approx(500.0)


def test_beta_with_example_fleet_is_150() -> None:
    """With the generator's example fleet (cheapest 1500 TL), beta = 150 TL."""
    assert ObjectiveConfig().beta(generate_instance(n_cargos=5, seed=1)) == pytest.approx(150.0)


def test_gamma_is_ratio_of_most_expensive_vehicle_cost() -> None:
    """gamma = 1.1 x cost of the most expensive vehicle type (strictly above one trip)."""
    assert ObjectiveConfig().gamma(fleet_instance()) == pytest.approx(3300.0)
    assert ObjectiveConfig(unassigned_penalty_ratio=2.0).gamma(fleet_instance()) == pytest.approx(
        6000.0
    )


# --------------------------------------------------------------------------- evaluate


def test_monetized_total() -> None:
    """Z = cost + alpha*R + beta*D + gamma*unassigned = 1000 + 60 + 20 + 3300."""
    b = evaluate(fleet_instance(), kpis(), ObjectiveConfig())
    assert isinstance(b, ObjectiveBreakdown)
    assert b.cost == pytest.approx(1000)
    assert b.rehandling == pytest.approx(60)
    assert b.cog == pytest.approx(20)
    assert b.unassigned == pytest.approx(3300)
    assert b.total == pytest.approx(4380)


def test_monetized_total_is_sum_of_terms() -> None:
    """The breakdown terms add up to the total."""
    b = evaluate(fleet_instance(), kpis(cost=2500, rehandling=7, cog=0.35, unassigned=2))
    assert b.total == pytest.approx(b.cost + b.rehandling + b.cog + b.unassigned)


def test_default_config_is_monetized_defaults() -> None:
    """evaluate without a config gives the same result as the default monetized config."""
    inst = fleet_instance()
    assert evaluate(inst, kpis()).total == pytest.approx(
        evaluate(inst, kpis(), ObjectiveConfig()).total
    )


def test_simple_mode_weighted_sum() -> None:
    """Simple mode: Z = w_cost*cost + w_rh*R + w_cog*D + w_un*unassigned (raw values)."""
    c = ObjectiveConfig(mode="simple", w_cost=1.0, w_rehandling=2.0, w_cog=10.0, w_unassigned=100)
    b = evaluate(fleet_instance(), kpis(), c)
    assert b.cost == pytest.approx(1000)
    assert b.rehandling == pytest.approx(6)
    assert b.cog == pytest.approx(2)
    assert b.unassigned == pytest.approx(100)
    assert b.total == pytest.approx(1108)


def test_simple_mode_ignores_monetized_parameters() -> None:
    """Simple mode does not use alpha/beta/gamma."""
    c = ObjectiveConfig(mode="simple", minutes_per_rehandling=99, cog_penalty_ratio=9)
    b = evaluate(fleet_instance(), kpis(), c)
    assert b.total == pytest.approx(1000 + 3 + 0.2 + 1)


def test_evaluate_end_to_end_with_compute_kpis() -> None:
    """A real plan with one rehandling and an off-centre load is priced correctly."""
    s1 = box("S1", stop=1, l=50, w=100, h=50, weight=10)
    s2 = box("S2", stop=2, l=50, w=100, h=50, weight=10)
    inst = make_instance([s1, s2], [van("V", cost=1000)])
    # S2 toward the door blocks S1; CoG is centred (x = 50, y = 50) -> D = 0
    sol = make_solution(load([Placement.of(s1, 0, 0, 0), Placement.of(s2, 50, 0, 0)]))
    b = evaluate(inst, compute_kpis(inst, sol), ObjectiveConfig())
    assert b.total == pytest.approx(1000 + 20)


# --------------------------------------------------------------------------- load_config


def test_load_config_from_toml(tmp_path: Path) -> None:
    """load_config reads [objective] and [objective.simple] from a TOML file."""
    p = tmp_path / "cfg.toml"
    p.write_text(
        "[objective]\n"
        'mode = "simple"\n'
        "minutes_per_rehandling = 3.0\n"
        "labour_cost_per_minute = 12.0\n"
        "cog_penalty_ratio = 0.2\n"
        "unassigned_penalty_ratio = 1.5\n"
        "[objective.simple]\n"
        "w_cost = 2.0\n"
        "w_rehandling = 3.0\n"
        "w_cog = 4.0\n"
        "w_unassigned = 5.0\n",
        encoding="utf-8",
    )
    c = load_config(p)
    assert c.mode == "simple"
    assert c.minutes_per_rehandling == 3.0
    assert c.labour_cost_per_minute == 12.0
    assert c.alpha == pytest.approx(36.0)
    assert c.cog_penalty_ratio == pytest.approx(0.2)
    assert c.unassigned_penalty_ratio == 1.5
    assert (c.w_cost, c.w_rehandling, c.w_cog, c.w_unassigned) == (2.0, 3.0, 4.0, 5.0)


def test_load_config_accepts_str_path() -> None:
    """load_config also accepts a plain string path."""
    path = REPO_ROOT / "configs" / "default.toml"
    assert load_config(str(path)) == load_config(path)


def test_load_default_config_file() -> None:
    """configs/default.toml loads and holds the documented defaults (alpha = 20)."""
    c = load_config(REPO_ROOT / "configs" / "default.toml")
    assert c.mode == "monetized"
    assert c.alpha == pytest.approx(20.0)
    assert c.cog_penalty_ratio == pytest.approx(0.10)
    assert c.unassigned_penalty_ratio == pytest.approx(1.1)


def test_load_config_none_uses_default_file() -> None:
    """load_config() with no path reads configs/default.toml."""
    assert load_config() == load_config(REPO_ROOT / "configs" / "default.toml")
