from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel

from app.impact_engine_v2 import compute_full_impact
from app.tradeoff_engine import analyze_tradeoffs

router = APIRouter(tags=["impact-tradeoff-v2"])


class ComputeImpactRequest(BaseModel):
    timeline: List[Dict[str, Any]]
    allocations: List[Dict[str, Any]]
    target_indicator: Optional[str] = None
    target_value: Optional[float] = None
    target_unit: Optional[str] = None
    target_direction: Optional[str] = None
    target_unit_label: Optional[str] = None
    current_budget: Optional[float] = None


@router.post("/api/impact/v2/compute")
def compute_impact(payload: ComputeImpactRequest) -> Dict[str, Any]:
    """
    Multi-domain Impact Engine (Phase 8): baseline (year 0) vs
    projected (final simulated year) for the target indicator AND
    every co-benefit indicator the policy's interventions can affect —
    from a REAL simulated timeline (see POST /api/simulations/v2/run),
    not the fast pre-simulation estimate in policy_engine_v2.py.

    Pass `current_budget` so that, when the target is not achieved,
    the response includes a linear-scaling `required_budget_estimate_crore`
    (spec section 28: "show required budget if it can be calculated").
    """
    return compute_full_impact(
        payload.timeline,
        payload.allocations,
        target_indicator=payload.target_indicator,
        target_value=payload.target_value,
        target_unit=payload.target_unit,
        target_direction=payload.target_direction,
        target_unit_label=payload.target_unit_label,
        current_budget=payload.current_budget,
    )


class AnalyzeTradeoffsRequest(BaseModel):
    candidate: Dict[str, Any]
    impact: Dict[str, Any]


@router.post("/api/tradeoffs/v2/analyze")
def analyze_tradeoffs_endpoint(payload: AnalyzeTradeoffsRequest) -> Dict[str, Any]:
    """
    Trade-off Engine (Phase 10): benefits / costs / risks / trade-offs
    for a candidate, given its Impact Engine output. Never hides
    negative impacts — environmental_side_effects is always populated
    from worsened co-benefits.
    """
    return analyze_tradeoffs(payload.candidate, payload.impact)
