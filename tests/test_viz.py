"""Tests for the optional Plotly load-plan view."""

from __future__ import annotations

import pytest

pytest.importorskip("plotly")

from cargo_loading.models import Cargo, CargoKind, Instance, Vehicle  # noqa: E402
from cargo_loading.solution import LoadedVehicle, Placement, Solution  # noqa: E402
from cargo_loading.viz import plot_load_plan, save_html  # noqa: E402

VAN = Vehicle("V", "Van", 200, 100, 100, max_payload=500, cost=1000)
CARGOS = [
    Cargo("A", 50, 50, 50, 10, stop=2),
    Cargo("B", 50, 50, 50, 10, stop=2, fragile=True),
    Cargo("C", 40, 30, 20, 3, stop=1, kind=CargoKind.SOFT),
    Cargo("D", 60, 40, 30, 8, stop=1),
]


@pytest.fixture
def instance() -> Instance:
    return Instance("tiny", 2, list(CARGOS), [VAN])


@pytest.fixture
def one_vehicle(instance: Instance) -> Solution:
    c = instance.cargo_by_id()
    load = LoadedVehicle(
        "V#1",
        "V",
        [
            Placement.of(c["A"], 0, 0, 0),
            Placement.of(c["B"], 0, 50, 0),
            Placement.of(c["C"], 100, 0, 0),
            Placement.of(c["D"], 100, 50, 0, rotated=True),
        ],
    )
    return Solution("tiny", loads=[load])


@pytest.fixture
def two_vehicles(instance: Instance) -> Solution:
    c = instance.cargo_by_id()
    first = LoadedVehicle(
        "V#1", "V", [Placement.of(c["A"], 0, 0, 0), Placement.of(c["C"], 50, 0, 0)]
    )
    second = LoadedVehicle(
        "V#2", "V", [Placement.of(c["B"], 0, 0, 0), Placement.of(c["D"], 50, 0, 0)]
    )
    return Solution("tiny", loads=[first, second])


def _parcels(fig) -> list:
    return [t for t in fig.data if t.type == "mesh3d" and (t.meta or {}).get("kind") == "parcel"]


def test_figure_builds(instance: Instance, one_vehicle: Solution) -> None:
    """A figure with true-proportion 3D scene and a KPI title is produced."""
    fig = plot_load_plan(instance, one_vehicle)
    assert fig.layout.scene.aspectmode == "data"
    assert "V#1" in fig.layout.title.text and "rehandling" in fig.layout.title.text


def test_one_mesh_per_parcel(instance: Instance, one_vehicle: Solution) -> None:
    """Exactly one parcel mesh trace is drawn per placed parcel."""
    assert len(_parcels(plot_load_plan(instance, one_vehicle))) == 4


def test_legend_one_entry_per_stop(instance: Instance, one_vehicle: Solution) -> None:
    """The legend lists each stop once, in stop order."""
    fig = plot_load_plan(instance, one_vehicle)
    entries = [t.name for t in fig.data if t.showlegend is not False]
    assert entries == ["Stop 1", "Stop 2"]


def test_hover_contains_cargo_ids(instance: Instance, one_vehicle: Solution) -> None:
    """Each parcel's hover text names its cargo id."""
    hovers = " ".join(t.hovertemplate for t in _parcels(plot_load_plan(instance, one_vehicle)))
    assert all(f"<b>{cid}</b>" in hovers for cid in "ABCD")


def test_fragile_and_soft_have_distinct_styles(instance: Instance, one_vehicle: Solution) -> None:
    """Fragile parcels get a thick outline and an F label; soft ones are translucent."""
    fig = plot_load_plan(instance, one_vehicle)
    styles = {
        t.meta["style"]: t.line.width for t in fig.data if (t.meta or {}).get("kind") == "edges"
    }
    assert styles["fragile"] > styles["box"]
    labels = [s for t in fig.data if (t.meta or {}).get("kind") == "parcel_label" for s in t.text]
    assert "F" in labels
    soft = next(t for t in _parcels(fig) if t.meta["cargo_id"] == "C")
    hard = next(t for t in _parcels(fig) if t.meta["cargo_id"] == "A")
    assert soft.opacity < hard.opacity


def test_two_vehicles_side_by_side(instance: Instance, two_vehicles: Solution) -> None:
    """Without a filter both vehicles are drawn, offset along y without overlapping."""
    fig = plot_load_plan(instance, two_vehicles)
    assert len(_parcels(fig)) == 4
    outlines = [t for t in fig.data if (t.meta or {}).get("kind") == "vehicle"]
    assert len(outlines) == 2
    y1 = [v for v in outlines[0].y if v is not None]
    y2 = [v for v in outlines[1].y if v is not None]
    assert max(y1) < min(y2)


def test_vehicle_uid_filter(instance: Instance, two_vehicles: Solution) -> None:
    """vehicle_uid keeps only that vehicle's parcels; an unknown uid raises KeyError."""
    fig = plot_load_plan(instance, two_vehicles, vehicle_uid="V#2")
    assert sorted(t.meta["cargo_id"] for t in _parcels(fig)) == ["B", "D"]
    assert "V#2" in fig.layout.title.text
    with pytest.raises(KeyError):
        plot_load_plan(instance, two_vehicles, vehicle_uid="nope")


def test_save_html(tmp_path, instance: Instance, one_vehicle: Solution) -> None:
    """save_html writes a standalone HTML file that loads plotly."""
    out = save_html(plot_load_plan(instance, one_vehicle, show_ids=True), tmp_path / "plan.html")
    assert "plotly" in out.read_text(encoding="utf-8")
