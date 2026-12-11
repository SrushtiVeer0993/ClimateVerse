from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app import persistence_v2, models
from app.impact_engine_v2 import compute_full_impact
from app.tradeoff_engine import analyze_tradeoffs

router = APIRouter(tags=["simulations-v2"])


def _get_run(db: Session, simulation_run_id: str) -> models.SimulationRun:
    run = db.get(models.SimulationRun, simulation_run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Simulation run not found")
    return run


@router.get("/api/simulations/v2/{simulation_run_id}")
def get_simulation(simulation_run_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    run = _get_run(db, simulation_run_id)
    return {
        "id": run.id,
        "scenario_id": run.scenario_id,
        "policy_id": run.policy_id,
        "status": run.status,
        "start_year": run.start_year,
        "num_years": run.num_years,
        "deadline": run.deadline,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
    }


@router.get("/api/simulations/v2/{simulation_run_id}/timeline")
def get_timeline(simulation_run_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    _get_run(db, simulation_run_id)
    return {"timeline": persistence_v2.get_simulation_timeline(db, simulation_run_id)}


@router.get("/api/simulations/v2/{simulation_run_id}/impacts")
def get_impacts(simulation_run_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Multi-domain Impact Engine (Phase 8) for a PERSISTED simulation run."""
    run = _get_run(db, simulation_run_id)
    if not run.policy_id:
        raise HTTPException(
            status_code=400, detail="This simulation run has no associated policy."
        )

    scenario = persistence_v2.get_scenario(db, run.scenario_id)
    allocations = persistence_v2.get_policy_allocations(db, run.policy_id)
    timeline = persistence_v2.get_simulation_timeline(db, simulation_run_id)

    return compute_full_impact(
        timeline,
        allocations,
        target_indicator=scenario.target_indicator if scenario else None,
        target_value=scenario.target_value if scenario else None,
        target_unit=scenario.target_unit if scenario else None,
        target_direction=((scenario.structured_requirement or {}).get("goal") or {}).get("target_direction") if scenario else None,
        target_unit_label=((scenario.structured_requirement or {}).get("goal") or {}).get("target_unit_label") if scenario else None,
        current_budget=scenario.budget_crore if scenario else None,
    )


@router.get("/api/simulations/v2/{simulation_run_id}/tradeoffs")
def get_tradeoffs(simulation_run_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Trade-off Engine (Phase 10) for a PERSISTED simulation run."""
    run = _get_run(db, simulation_run_id)
    if not run.policy_id:
        raise HTTPException(
            status_code=400, detail="This simulation run has no associated policy."
        )

    policy = persistence_v2.get_policy(db, run.policy_id)
    scenario = persistence_v2.get_scenario(db, run.scenario_id)
    allocations = persistence_v2.get_policy_allocations(db, run.policy_id)
    timeline = persistence_v2.get_simulation_timeline(db, simulation_run_id)

    impact = compute_full_impact(
        timeline,
        allocations,
        target_indicator=scenario.target_indicator if scenario else None,
        target_value=scenario.target_value if scenario else None,
        target_unit=scenario.target_unit if scenario else None,
        target_direction=((scenario.structured_requirement or {}).get("goal") or {}).get("target_direction") if scenario else None,
        target_unit_label=((scenario.structured_requirement or {}).get("goal") or {}).get("target_unit_label") if scenario else None,
        current_budget=scenario.budget_crore if scenario else None,
    )
    candidate = policy.candidate_snapshot or {
        "name": policy.name,
        "allocations": allocations,
        "total_cost_crore": policy.cost_crore,
        "validation": {"issues": []},
    }
    return analyze_tradeoffs(candidate, impact)
