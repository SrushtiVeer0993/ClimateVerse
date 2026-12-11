from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app import persistence_v2

router = APIRouter(tags=["scenarios-v2"])


class CreateScenarioRequest(BaseModel):
    requirement: Dict[str, Any]
    name: Optional[str] = None


@router.post("/api/scenarios/v2")
def create_scenario(
    payload: CreateScenarioRequest, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Persists a Copilot structured_requirement (see
    app/copilot.py:build_structured_requirement, or POST
    /api/copilot/analyze's `structured_requirement` field) as a
    Scenario row. Does not generate or persist policies — see POST
    /api/scenarios/v2/{scenario_id}/policies/generate for that.
    """
    if not payload.requirement.get("domain"):
        raise HTTPException(
            status_code=400,
            detail="requirement.domain is required to create a scenario.",
        )
    scenario = persistence_v2.create_scenario_from_requirement(
        db, payload.requirement, name=payload.name
    )
    return _scenario_out(scenario)


@router.get("/api/scenarios/v2/{scenario_id}")
def get_scenario(scenario_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    scenario = persistence_v2.get_scenario(db, scenario_id)
    if not scenario:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return _scenario_out(scenario)


def _scenario_out(scenario) -> Dict[str, Any]:
    return {
        "id": scenario.id,
        "name": scenario.name,
        "city_id": scenario.city_id,
        "source": scenario.source,
        "domain": scenario.domain,
        "target_indicator": scenario.target_indicator,
        "target_value": scenario.target_value,
        "target_unit": scenario.target_unit,
        "target_unit_label": ((scenario.structured_requirement or {}).get("goal") or {}).get("target_unit_label"),
        "baseline_value": ((scenario.structured_requirement or {}).get("goal") or {}).get("baseline_value"),
        "baseline_source": ((scenario.structured_requirement or {}).get("goal") or {}).get("baseline_source"),
        "budget_crore": scenario.budget_crore,
        "deadline": scenario.deadline,
        "requested_interventions": scenario.requested_interventions,
        "unsupported_requests": scenario.unsupported_requests,
        "constraints": scenario.constraints,
        "structured_requirement": scenario.structured_requirement,
        "created_at": scenario.created_at.isoformat() if scenario.created_at else None,
    }
