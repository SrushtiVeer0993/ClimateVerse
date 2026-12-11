from typing import Any, Dict, Optional

from fastapi import APIRouter
from pydantic import BaseModel

from app.policy_engine_v2 import generate_candidate_policies

router = APIRouter(tags=["policy-engine-v2"])


class StructuredRequirementIn(BaseModel):
    domain: Optional[str] = None
    goal: Optional[Dict[str, Any]] = None
    budget: Optional[Dict[str, Any]] = None
    deadline: Optional[int] = None
    requested_interventions: Optional[list] = None
    unsupported_requests: Optional[list] = None
    constraints: Optional[list] = None
    location: Optional[str] = None


class GeneratePoliciesRequest(BaseModel):
    requirement: StructuredRequirementIn
    num_candidates: int = 8


@router.post("/api/policies/v2/generate")
def generate_policies_v2(payload: GeneratePoliciesRequest) -> Dict[str, Any]:
    """
    Dynamic candidate-policy generation (Phase 5).

    Takes a structured climate requirement (the same shape Copilot
    produces as `structured_requirement`, see app/copilot.py) and
    returns 5-8 diverse candidate policies built from the Intervention
    registry — never a fixed catalogue of pre-defined templates.
    """
    requirement = payload.requirement.dict()
    return generate_candidate_policies(requirement, num_candidates=payload.num_candidates)
