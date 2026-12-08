from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .recovery import run
from .scenarios import scenarios

app = FastAPI(title="Reroute", version="0.1.0")
catalog = scenarios()


class RecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy: Literal["both", "greedy", "optimized"] = "both"
    candidate_limit: int = Field(default=25, ge=1, le=250)
    time_limit_s: float = Field(default=5, gt=0, le=60, allow_inf_nan=False)


@app.get("/scenarios")
def list_scenarios():
    return [dict(id=s.id, description=s.description, provenance=s.provenance) for s in catalog.values()]


@app.get("/scenarios/{scenario_id}")
def scenario_detail(scenario_id: str):
    if scenario_id not in catalog:
        raise HTTPException(status_code=404, detail="Unknown scenario")
    return catalog[scenario_id]


@app.post("/scenarios/{scenario_id}/recover")
def recover(scenario_id: str, request: RecoveryRequest):
    strategies = ("greedy", "optimized") if request.strategy == "both" else (request.strategy,)
    return run(scenario_detail(scenario_id), strategies, request.candidate_limit, request.time_limit_s)
