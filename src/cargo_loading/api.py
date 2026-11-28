"""Minimal HTTP API: one `POST /optimize` endpoint (plus `GET /health`).

Run:  uvicorn cargo_loading.api:app --reload      (then open http://127.0.0.1:8000/docs)

The request body is the same instance JSON as everywhere else (validated by the pydantic
`InstanceSchema`) plus solver options; the response contains the plan in the same
`SolutionSchema` format, the validator verdict, the KPIs and the objective breakdown.
FastAPI generates the OpenAPI documentation from these models automatically, so the
JSON schemas in docs/schemas/ and the API can never drift apart.

Safety limits: the metaheuristic budget is capped (`MAX_EVALS`) and requests with more
than `MAX_PARCELS` parcels are rejected, so a single request cannot occupy the server
for hours. The endpoint is a plain (sync) function: FastAPI runs it in a worker thread,
which is the right choice for CPU-bound work like this.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import __version__
from .kpi import compute_kpis
from .objective import ObjectiveConfig, evaluate
from .schemas import InstanceSchema, SolutionSchema
from .solver import solve
from .validator import validate

MAX_EVALS = 500
MAX_PARCELS = 400


class ObjectiveParams(BaseModel):
    """TL parameters of the monetised objective (docs/PROBLEM_DEFINITION.md §7)."""

    minutes_per_rehandling: float = Field(2.0, ge=0)
    labour_cost_per_minute: float = Field(10.0, ge=0)
    cog_penalty_ratio: float = Field(0.10, ge=0)
    unassigned_penalty_ratio: float = Field(1.1, ge=0)


class OptimizeRequest(BaseModel):
    instance: InstanceSchema
    method: Literal["first_fit", "extreme_points", "brkga", "sa"] = "extreme_points"
    soft_strategy: Literal["individual", "zone", "virtual"] = "individual"
    support_ratio: float = Field(0.8, gt=0, le=1)
    seed: int = 0
    max_evals: int = Field(100, ge=1, le=MAX_EVALS, description="decoder calls (brkga / sa)")
    vehicle_id: str | None = Field(None, description="restrict the plan to one vehicle type")
    objective: ObjectiveParams = ObjectiveParams()


class Violation(BaseModel):
    code: str
    message: str
    vehicle_uid: str | None
    cargo_ids: list[str]


class ObjectiveBreakdownModel(BaseModel):
    cost: float
    rehandling: float
    cog: float
    unassigned: float
    total: float


class OptimizeResponse(BaseModel):
    valid: bool
    violations: list[Violation]
    kpis: dict
    objective: ObjectiveBreakdownModel
    solution: SolutionSchema


app = FastAPI(
    title="cargo-load-optimizer",
    version=__version__,
    description="Vehicle assignment and LIFO-aware 3D load planning for a fixed route.",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post("/optimize", response_model=OptimizeResponse)
def optimize(req: OptimizeRequest) -> OptimizeResponse:
    instance = req.instance.to_model()
    if len(instance.cargos) > MAX_PARCELS:
        raise HTTPException(413, f"at most {MAX_PARCELS} parcels per request")
    if req.vehicle_id is not None and req.vehicle_id not in instance.vehicle_by_id():
        raise HTTPException(422, f"unknown vehicle_id {req.vehicle_id!r}")

    cfg = ObjectiveConfig(**req.objective.model_dump())
    sol = solve(
        instance,
        req.method,
        vehicle_id=req.vehicle_id,
        support_ratio=req.support_ratio,
        seed=req.seed,
        soft_strategy=req.soft_strategy,
        max_evals=req.max_evals,
        objective=cfg,
    )
    report = validate(instance, sol, support_ratio=req.support_ratio, allow_unassigned=True)
    kpis = compute_kpis(instance, sol)
    z = evaluate(instance, kpis, cfg)
    return OptimizeResponse(
        valid=report.is_valid,
        violations=[
            Violation(
                code=v.code.value,
                message=v.message,
                vehicle_uid=v.vehicle_uid,
                cargo_ids=list(v.cargo_ids),
            )
            for v in report.violations
        ],
        kpis=asdict(kpis),
        objective=ObjectiveBreakdownModel(**asdict(z)),
        solution=SolutionSchema.from_model(sol),
    )
