"""HTTP API tests (FastAPI TestClient, no server needed)."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from cargo_loading.api import MAX_EVALS, MAX_PARCELS, app  # noqa: E402
from cargo_loading.generator import generate_instance  # noqa: E402
from cargo_loading.schemas import SolutionSchema  # noqa: E402

client = TestClient(app)


def _instance(n: int = 20) -> dict:
    return generate_instance(n_cargos=n, n_stops=3, seed=1).to_dict()


def test_health() -> None:
    """GET /health answers ok."""
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_optimize_returns_valid_complete_plan() -> None:
    """POST /optimize with defaults returns a valid plan in the solution schema."""
    r = client.post("/optimize", json={"instance": _instance()})
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is True and body["violations"] == []
    sol = SolutionSchema.model_validate(body["solution"]).to_model()
    assert sol.unassigned == [] and sum(len(lv.placements) for lv in sol.loads) == 20
    assert body["objective"]["total"] >= body["objective"]["cost"] > 0
    assert body["kpis"]["n_vehicles"] == len(sol.loads)


def test_metaheuristic_and_options_are_passed_through() -> None:
    """Method, budget, soft strategy and objective parameters reach the solver."""
    r = client.post(
        "/optimize",
        json={
            "instance": _instance(15),
            "method": "sa",
            "max_evals": 10,
            "soft_strategy": "virtual",
            "objective": {"minutes_per_rehandling": 5},
        },
    )
    assert r.status_code == 200
    meta = r.json()["solution"]["meta"]
    assert r.json()["solution"]["algorithm"] == "sa"
    assert meta["max_evals"] == 10 and meta["soft_strategy"] == "virtual"


def test_vehicle_restriction() -> None:
    """vehicle_id restricts the plan to one type; an unknown type is a 422."""
    r = client.post("/optimize", json={"instance": _instance(), "vehicle_id": "V1"})
    assert {lv["vehicle_id"] for lv in r.json()["solution"]["loads"]} == {"V1"}
    r = client.post("/optimize", json={"instance": _instance(), "vehicle_id": "NOPE"})
    assert r.status_code == 422


@pytest.mark.parametrize(
    "patch",
    [
        {"method": "magic"},
        {"max_evals": MAX_EVALS + 1},
        {"support_ratio": 1.5},
        {"soft_strategy": "liquid"},
    ],
)
def test_invalid_options_are_rejected(patch: dict) -> None:
    """Out-of-range or unknown options give a 422 validation error."""
    r = client.post("/optimize", json={"instance": _instance(5), **patch})
    assert r.status_code == 422


def test_invalid_instance_is_rejected() -> None:
    """A schema violation inside the instance (negative weight) is a 422."""
    inst = _instance(5)
    inst["cargos"][0]["weight"] = -1
    assert client.post("/optimize", json={"instance": inst}).status_code == 422


def test_too_many_parcels_is_rejected() -> None:
    """Requests above the parcel limit are refused (413) instead of running for long."""
    inst = generate_instance(n_cargos=MAX_PARCELS + 1, seed=0).to_dict()
    assert client.post("/optimize", json={"instance": inst}).status_code == 413
