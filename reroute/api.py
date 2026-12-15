from math import isfinite
from os import getenv
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .demo import CANDIDATE_LIMIT, SOLVER_LIMIT_S, DemoAdmission
from .recovery import run
from .scenarios import scenarios

router = APIRouter()
catalog = scenarios()


async def validation_error(_request: Request, exc: RequestValidationError):
    # The decoder accepts nonfinite floats, but JSON cannot echo them as numbers.
    detail = jsonable_encoder(exc.errors(), custom_encoder={
        float: lambda value: value if isfinite(value) else str(value),
    })
    return JSONResponse(status_code=422, content={"detail": detail})


class RecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy: Literal["both", "greedy", "optimized"] = "both"
    candidate_limit: int = Field(default=25, ge=1, le=250)
    time_limit_s: float = Field(default=5, gt=0, le=60, allow_inf_nan=False)


@router.get("/healthz", include_in_schema=False)
def health():
    return {"status": "ok"}


@router.get("/scenarios")
def list_scenarios():
    return [dict(id=s.id, description=s.description, provenance=s.provenance) for s in catalog.values()]


@router.get("/scenarios/{scenario_id}")
def scenario_detail(scenario_id: str):
    if scenario_id not in catalog:
        raise HTTPException(status_code=404, detail="Unknown scenario")
    return catalog[scenario_id]


@router.post("/scenarios/{scenario_id}/recover")
def recover(scenario_id: str, request: RecoveryRequest, http_request: Request):
    scenario = scenario_detail(scenario_id)
    if http_request.app.state.public_demo and (
        request.candidate_limit > CANDIDATE_LIMIT or request.time_limit_s > SOLVER_LIMIT_S
    ):
        raise HTTPException(status_code=422, detail=(
            f"Public demo limits are {CANDIDATE_LIMIT} candidates and {SOLVER_LIMIT_S} solver seconds."
        ))
    strategies = ("greedy", "optimized") if request.strategy == "both" else (request.strategy,)
    return run(scenario, strategies, request.candidate_limit, request.time_limit_s)


def create_app(public_demo: bool = False) -> FastAPI:
    app = FastAPI(title="Reroute", version="0.1.0")
    app.state.public_demo = public_demo
    if public_demo:
        app.add_middleware(DemoAdmission)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.include_router(router)
    dashboard = Path(__file__).resolve().parent.parent / "web" / "dist"
    if dashboard.is_dir():
        app.mount("/", StaticFiles(directory=dashboard, html=True), name="dashboard")
    return app


app = create_app(public_demo=getenv("REROUTE_PUBLIC_DEMO") == "1")
