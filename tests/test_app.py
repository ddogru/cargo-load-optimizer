"""Headless smoke tests of the Streamlit demo (streamlit.testing)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


def _by_label(widgets, label: str):
    return next(w for w in widgets if w.label == label)


def _app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    return at


def test_app_starts_and_shows_the_default_instance() -> None:
    """The page renders without errors and shows instance metrics."""
    at = _app()
    labels = [m.label for m in at.metric]
    assert "Parcels" in labels and "Stops" in labels


def test_solve_with_extreme_points_shows_a_valid_plan() -> None:
    """Pressing Solve produces KPIs and a validator success message."""
    at = _app()
    at.button[0].click().run()
    assert not at.exception
    assert any("all hard constraints satisfied" in s.value for s in at.success)
    assert "Rehandling" in [m.label for m in at.metric]


def test_metaheuristic_runs_with_small_budget() -> None:
    """SA with a small budget completes from the app."""
    at = _app()
    _by_label(at.sidebar.selectbox, "Algorithm").select_index(3).run()  # simulated annealing
    _by_label(at.sidebar.slider, "Evaluations (decoder calls)").set_value(10).run()
    at.button[0].click().run()
    assert not at.exception
    assert any("all hard constraints satisfied" in s.value for s in at.success)


def test_custom_synthetic_source() -> None:
    """The custom generator path works and changes the parcel count."""
    at = _app()
    at.sidebar.radio[0].set_value("Custom synthetic").run()
    _by_label(at.sidebar.slider, "Parcels").set_value(12).run()
    assert not at.exception
    parcels = next(m for m in at.metric if m.label == "Parcels")
    assert parcels.value == "12"
