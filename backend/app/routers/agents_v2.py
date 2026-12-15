from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app import persistence_v2
from app.impact_engine_v2 import compute_full_impact
from app.tradeoff_engine import analyze_tradeoffs
from app.agents_v2 import (
    SUGGESTED_QUESTIONS,
    build_briefing,
    describe_target,
    run_agent_debate,
    run_debate,
    to_persistable,
)

router = APIRouter(tags=["agents-v2"])


class AnalyzeCandidateRequest(BaseModel):
    candidate: Dict[str, Any]
    timeline: List[Dict[str, Any]]
    topic: Optional[str] = None
    impact: Optional[Dict[str, Any]] = None
    tradeoffs: Optional[Dict[str, Any]] = None


def _scenario_ctx(scenario, candidate: Dict[str, Any]) -> Dict[str, Any]:
    """The user's requirements, as the debate needs them."""
    goal = ((scenario.structured_requirement or {}).get("goal") or {}) if scenario else {}
    ctx = {
        "city": ((scenario.structured_requirement or {}).get("location") if scenario else None),
        "original_goal": goal,
        "budget_crore": scenario.budget_crore if scenario else None,
        "deadline": scenario.deadline if scenario else None,
        "target_indicator": candidate.get("target_indicator") or (scenario.target_indicator if scenario else None),
        "action": goal.get("action"),
    }
    ctx["target_text"] = describe_target({**candidate, "target_indicator": ctx["target_indicator"]}, ctx["action"])
    return ctx


@router.post("/api/agents/v2/analyze")
def analyze_candidate(payload: AnalyzeCandidateRequest) -> Dict[str, Any]:
    """
    Multi-agent analysis (Phase 11) for an already-generated candidate
    policy + its already-simulated timeline (see POST
    /api/policies/v2/generate and POST /api/simulations/v2/run).

    Pass `impact` (POST /api/impact/v2/compute) and `tradeoffs`
    (POST /api/tradeoffs/v2/analyze) too, if you have them, so the
    Policy Synthesizer uses the real simulated baseline/projected/
    target_status and trade-off analysis instead of the fast
    pre-simulation estimate.
    """
    return run_agent_debate(
        payload.candidate,
        payload.timeline,
        topic=payload.topic,
        impact=payload.impact,
        tradeoffs=payload.tradeoffs,
    )


@router.get("/api/agents/v2/{policy_id}/context")
def debate_context(policy_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """What the Debate page shows before a debate starts: the selected policy and its requirements."""
    policy = persistence_v2.get_policy(db, policy_id)
    if not policy or not policy.candidate_snapshot:
        raise HTTPException(status_code=404, detail="Policy not found")
    scenario = persistence_v2.get_scenario(db, policy.scenario_id)
    candidate = policy.candidate_snapshot
    latest_run = persistence_v2.get_latest_simulation_for_policy(db, policy_id)
    return {
        "policy": build_briefing(candidate, _scenario_ctx(scenario, candidate), policy.name),
        "suggested_questions": SUGGESTED_QUESTIONS,
        "has_simulation": latest_run is not None,
    }


@router.post("/api/agents/v2/{policy_id}/analyze")
def analyze_persisted_policy(
    policy_id: str,
    topic: Optional[str] = None,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Runs the multi-agent debate for a PERSISTED policy's latest simulation and
    persists it through the existing AgentOutput/Debate/DebateMessage tables.

    `topic` is the user's question about this exact policy. Only specialists
    relevant to its interventions and modelled effects are selected.
    """
    policy = persistence_v2.get_policy(db, policy_id)
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    run = persistence_v2.get_latest_simulation_for_policy(db, policy_id)
    if not run:
        raise HTTPException(
            status_code=400,
            detail=f"Policy {policy_id} hasn't been simulated yet — call POST "
            f"/api/policies/v2/{policy_id}/simulate first.",
        )

    scenario = persistence_v2.get_scenario(db, policy.scenario_id)
    structured = (scenario.structured_requirement or {}) if scenario else {}
    if not structured.get("goal"):
        raise HTTPException(status_code=422, detail={
            "category": "missing_policy_context",
            "message": "The selected policy has no stored original goal to assess against.",
            "guidance": "Regenerate or relink this policy to a scenario with a defined goal.",
        })
    allocations = persistence_v2.get_policy_allocations(db, policy_id)
    timeline = persistence_v2.get_simulation_timeline(db, run.id)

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
        "strategy": policy.strategy,
        "allocations": allocations,
        "total_cost_crore": policy.cost_crore,
        "feasible": policy.feasible,
        "validation": {"issues": []},
        "evaluation": {},
    }
    tradeoffs = analyze_tradeoffs(candidate, impact)

    ctx = _scenario_ctx(scenario, candidate)
    debate = run_debate(candidate, timeline, topic, ctx, tradeoffs=tradeoffs)
    persisted = persistence_v2.persist_agent_debate(db, policy_id, run.id, to_persistable(debate))

    return {
        "debate_id": persisted.id,
        "impact": impact,
        "tradeoffs": tradeoffs,
        "debate": debate,
        "agent_debate": to_persistable(debate),
    }
