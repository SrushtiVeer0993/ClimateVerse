from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel

from app.simulation_v2 import run_policy_simulation

router = APIRouter(tags=["simulation-v2"])


class AllocationIn(BaseModel):
    intervention_id: str
    quantity: float
    cost_crore: float = 0.0


class RunSimulationRequest(BaseModel):
    allocations: List[AllocationIn]
    start_year: int = 2025
    num_years: int = 10
    deadline: Optional[int] = None


@router.post("/api/simulations/v2/run")
def run_simulation_v2(payload: RunSimulationRequest) -> Dict[str, Any]:
    """
    Modular year-by-year simulation (Phase 7) for a given set of
    intervention allocations — typically a candidate policy's
    `allocations` list from POST /api/policies/v2/generate, passed
    straight through.

    Returns {"timeline": [...one YearState per year...], "baseline":
    {...}, "final_state": {...}}.
    """
    allocations = [a.dict() for a in payload.allocations]
    return run_policy_simulation(
        allocations,
        start_year=payload.start_year,
        num_years=payload.num_years,
        deadline=payload.deadline,
    )
