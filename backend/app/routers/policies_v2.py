import copy
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app import persistence_v2
from app.policy_engine_v2 import generate_candidate_policies

router = APIRouter(tags=["policies-v2"])


@router.post("/api/scenarios/v2/{scenario_id}/policies/generate")
def generate_policies_for_scenario(
    scenario_id: str, num_candidates: int = 8, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Dynamically generates candidate policies for a persisted scenario
    (stateless — see app/policy_engine_v2.py; nothing is saved by this
    call). Use POST /api/scenarios/v2/{scenario_id}/policies to persist
    whichever candidate the person picks.
    """
    scenario = persistence_v2.get_scenario(db, scenario_id)
    if not scenario:
        raise HTTPException(status_code=404, detail="Scenario not found")

    return generate_candidate_policies(
        scenario.structured_requirement or {}, num_candidates=num_candidates
    )


@router.post("/api/scenarios/v2/{scenario_id}/policies/generate-and-save")
def generate_and_save_policies_for_scenario(
    scenario_id: str, num_candidates: int = 8, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    The ONE authoritative policy-generation call used by the
    integrated Copilot -> Policy Designer flow: generates candidates
    with app/policy_engine_v2.py (dynamic, deduplicated, no fixed
    templates, no hidden single score) and immediately persists every
    one as a real Policy row against this scenario — replacing any
    v2 policies already generated for it, so repeated clicks don't
    accumulate duplicates.

    Returns {"supported": false, "reason": "..."} when the domain/
    interventions can't support any candidate, or
    {"supported": true, "count": N, "note"?: "..."} — `note` is
    present only when fewer than 6 genuinely distinct policies were
    available (never fabricated to hit a target count). The frontend
    then re-fetches GET /api/policies/scenario/{scenario_id} (the
    existing, unmodified endpoint) to display them, since every
    persisted field there is fully populated for v2 policies too.
    """
    scenario = persistence_v2.get_scenario(db, scenario_id)
    if not scenario:
        raise HTTPException(status_code=404, detail="Scenario not found")

    result = persistence_v2.generate_and_save_policies(
        db, scenario_id, scenario.structured_requirement or {}, num_candidates=num_candidates
    )
    if not result["supported"]:
        return {"supported": False, "reason": result["reason"]}

    response = {"supported": True, "count": len(result["policies"])}
    if "note" in result:
        response["note"] = result["note"]
    return response


class PersistPolicyRequest(BaseModel):
    candidate: Dict[str, Any]


@router.post("/api/scenarios/v2/{scenario_id}/policies")
def save_policy(
    scenario_id: str, payload: PersistPolicyRequest, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Persists ONE chosen candidate (from the generate call above) for this scenario."""
    scenario = persistence_v2.get_scenario(db, scenario_id)
    if not scenario:
        raise HTTPException(status_code=404, detail="Scenario not found")

    policy = persistence_v2.persist_candidate_as_policy(
        db,
        scenario_id,
        payload.candidate,
        requirement=scenario.structured_requirement or {},
    )
    return _policy_out(db, policy)


@router.get("/api/policies/v2/scenario/{scenario_id}")
def list_policies(scenario_id: str, db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    policies = persistence_v2.list_policies_for_scenario(db, scenario_id)
    return [_policy_out(db, p) for p in policies]


@router.get("/api/policies/v2/{policy_id}")
def get_policy(policy_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    policy = persistence_v2.get_policy(db, policy_id)
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    return _policy_out(db, policy)


@router.get("/api/policies/v2/{policy_id}/detail")
def get_policy_detail(policy_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    Implementation plan for the selected policy. Policy candidates and rankings
    are not regenerated; deterministic intervention playbooks define its steps,
    with an optional local Ollama explanation saved for this specific policy.
    """
    import logging

    from app.implementation_planner import (
        PHASE_NAMES,
        PLAN_VERSION,
        build_implementation_plan,
        enrich_implementation_plan_with_ollama,
    )

    policy = persistence_v2.get_policy(db, policy_id)
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    snapshot = policy.candidate_snapshot
    if policy.source != "v2" or not snapshot:
        raise HTTPException(
            status_code=409,
            detail="This policy was not generated by Policy Engine V2, so it has no implementation plan.",
        )

    scenario = persistence_v2.get_scenario(db, policy.scenario_id)
    requirement = scenario.structured_requirement or {} if scenario else {}
    plan = copy.deepcopy(snapshot.get("implementation_plan"))
    plan_changed = False
    if (
        not plan
        or len(plan.get("implementation_phases", [])) != len(PHASE_NAMES)
        or (plan.get("generated_by") or {}).get("plan_version") != PLAN_VERSION
    ):
        try:
            plan = build_implementation_plan(
                {
                    **snapshot,
                    "policy_id": policy.id,
                    "structured_requirement": requirement,
                }
            )
        except Exception:
            logging.getLogger(__name__).exception("Implementation plan failed for %s", policy_id)
            raise HTTPException(
                status_code=500,
                detail="The implementation plan could not be generated for this policy.",
            )
        plan_changed = True

    generated_by = plan.setdefault("generated_by", {})
    ollama_status = generated_by.get("ollama_plan_status")
    should_generate_with_ollama = (
        not generated_by.get("ollama_plan")
        and ollama_status not in ("failed", "unavailable")
    )
    if should_generate_with_ollama:
        plan = enrich_implementation_plan_with_ollama(
            plan,
            {**snapshot, "policy_id": policy.id},
            requirement,
        )
        plan_changed = True

    if plan_changed:
        policy.candidate_snapshot = {**snapshot, "implementation_plan": plan}
        db.commit()

    feasibility = snapshot.get("feasibility") or {}

    # Plain-language view for citizens — presentation only, built fresh from the
    # stored snapshot on every request (nothing extra is saved).
    try:
        from app.implementation_planner import build_citizen_summary
        plain_summary = build_citizen_summary(
            {**snapshot, "policy_id": policy.id},
            {"city": ((scenario.structured_requirement or {}).get("location") if scenario else None)},
        )
    except Exception:
        logging.getLogger(__name__).exception("Plain-language summary failed for %s", policy_id)
        plain_summary = None

    return {
        "plain_summary": plain_summary,
        "policy_id": policy.id,
        "scenario_id": policy.scenario_id,
        "title": policy.name,
        "description": policy.description,
        "objective": snapshot.get("objective"),
        "domain": snapshot.get("domain"),
        "interventions": snapshot.get("interventions", []),
        "allocations": snapshot.get("allocations", []),
        "cost": {
            "total_cost_crore": snapshot.get("total_cost_crore"),
            "budget_crore": snapshot.get("budget"),
            "label": "Estimated by the cost model",
        },
        "impact": {
            "primary": snapshot.get("primary_impact"),
            "co_benefits": snapshot.get("co_benefits", []),
            "target": {
                "value": snapshot.get("target"),
                "unit": snapshot.get("target_unit_label") or snapshot.get("target_unit"),
                "direction": snapshot.get("target_direction"),
                "gap": snapshot.get("target_gap"),
                "status": snapshot.get("target_status"),
            },
            "basis": "Linear single-step projection from model-assumption coefficients; not a validated forecast.",
        },
        "feasibility": feasibility,
        "implementation_plan": plan,
        "stakeholders": plan.get("responsible_agencies", []),
        "kpis": plan.get("kpis", []),
        "monitoring": {
            "plan": plan.get("monitoring_plan", []),
            "evaluation": plan.get("evaluation_approach"),
        },
        "risks": plan.get("risks", []),
        "assumptions": plan.get("assumptions", []),
        "limitations": plan.get("limitations", []),
        "timeline": snapshot.get("timeline"),
        "illustrative_metrics": {
            "note": "Heuristic placeholders for legacy pages only — not model predictions.",
            "values": {
                "jobs_created": policy.jobs_created,
                "roi_pct": policy.roi_pct,
                "citizen_acceptance": policy.citizen_acceptance,
            },
            "labels": persistence_v2.HEURISTIC_LEGACY_FIELDS,
        },
    }


class SimulatePolicyRequest(BaseModel):
    start_year: int = 2025
    num_years: int = 10


@router.post("/api/policies/v2/{policy_id}/simulate")
def simulate_policy(
    policy_id: str, payload: SimulatePolicyRequest, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Runs and persists a full year-by-year simulation for a persisted policy."""
    from app.simulation_v2 import run_simulation

    policy = persistence_v2.get_policy(db, policy_id)
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    scenario = persistence_v2.get_scenario(db, policy.scenario_id)
    allocations = persistence_v2.get_policy_allocations(db, policy_id)

    timeline = run_simulation(
        allocations,
        start_year=payload.start_year,
        num_years=payload.num_years,
        deadline=scenario.deadline if scenario else None,
        baseline_overrides={
            ((scenario.structured_requirement or {}).get("goal") or {}).get("indicator"): ((scenario.structured_requirement or {}).get("goal") or {}).get("baseline_value")
        } if scenario and ((scenario.structured_requirement or {}).get("goal") or {}).get("baseline_source") == "user_provided" else None,
    )

    run = persistence_v2.persist_simulation(
        db,
        scenario_id=policy.scenario_id,
        policy_id=policy_id,
        timeline=timeline,
        start_year=payload.start_year,
        num_years=payload.num_years,
        deadline=scenario.deadline if scenario else None,
    )

    return {"simulation_run_id": run.id, "timeline": timeline}


@router.get("/api/policies/v2/{policy_id}/report")
def get_policy_report(policy_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    A markdown report for a persisted, simulated policy — target
    achievement, co-benefits, trade-offs, and an explicit "Assumptions
    & Model Limitations" section (spec section 27).
    """
    from app.impact_engine_v2 import compute_full_impact
    from app.tradeoff_engine import analyze_tradeoffs

    policy = persistence_v2.get_policy(db, policy_id)
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    scenario = persistence_v2.get_scenario(db, policy.scenario_id)
    allocations = persistence_v2.get_policy_allocations(db, policy_id)
    run = persistence_v2.get_latest_simulation_for_policy(db, policy_id)

    if not run:
        raise HTTPException(
            status_code=400,
            detail="This policy hasn't been simulated yet — call POST "
            f"/api/policies/v2/{policy_id}/simulate first.",
        )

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
        "allocations": allocations,
        "total_cost_crore": policy.cost_crore,
        "validation": {"issues": []},
    }
    tradeoffs = analyze_tradeoffs(candidate, impact)

    markdown = _build_report_markdown(policy, scenario, allocations, impact, tradeoffs)
    return {"policy_id": policy_id, "markdown": markdown}


def _policy_out(db: Session, policy) -> Dict[str, Any]:
    allocations = persistence_v2.get_policy_allocations(db, policy.id)
    return {
        "id": policy.id,
        "scenario_id": policy.scenario_id,
        "name": policy.name,
        "description": policy.description,
        "source": policy.source,
        "strategy": policy.strategy,
        "total_cost_crore": policy.cost_crore,
        "feasible": policy.feasible,
        "feasibility": (policy.candidate_snapshot or {}).get("feasibility"),
        "allocations": allocations,
        "created_at": policy.created_at.isoformat() if policy.created_at else None,
    }


def _build_report_markdown(policy, scenario, allocations, impact, tradeoffs) -> str:
    lines = [
        f"# Policy Report: {policy.name}",
        "",
        f"**Strategy:** {policy.strategy or 'n/a'}  ",
        f"**Total cost:** ₹{policy.cost_crore:,.1f} crore  ",
        "",
        "## Allocations",
        "",
    ]
    for a in allocations:
        lines.append(f"- {a['quantity']:,} {a['unit']} of {a['intervention_id']} (₹{a['cost_crore']:,.1f} crore)")

    target_impact = impact.get("target_impact")
    if target_impact:
        lines += [
            "",
            "## Target Achievement",
            "",
            f"**Indicator:** {target_impact['indicator']}  ",
            f"**Baseline:** {target_impact['baseline']} {target_impact.get('unit', '')}  ",
            f"**Projected:** {target_impact['projected']} {target_impact.get('unit', '')}  ",
        ]
        if target_impact.get("target") is not None:
            lines.append(
                f"**Target:** {target_impact['target']} {target_impact.get('target_unit', '')} "
                f"→ **{target_impact.get('target_status', 'n/a')}**  "
            )
            if target_impact.get("required_budget_estimate_crore"):
                lines.append(
                    f"**Estimated budget to reach target:** ₹{target_impact['required_budget_estimate_crore']:,.1f} crore "
                    "(rough linear estimate, not a guarantee)  "
                )

    if impact.get("co_benefits"):
        lines += ["", "## Co-benefits & Side Effects", ""]
        for c in impact["co_benefits"]:
            lines.append(f"- {c['indicator']}: {c['direction']} ({c.get('percentage_change')}%)")

    if tradeoffs.get("trade_offs"):
        lines += ["", "## Trade-offs", ""]
        for t in tradeoffs["trade_offs"]:
            lines.append(f"- {t}")

    lines += [
        "",
        "## Assumptions & Model Limitations",
        "",
        "ClimateVerse is a decision-support prototype using simplified models "
        "and configured assumptions. Results are projections under those "
        "assumptions, not guaranteed real-world forecasts. All cost and impact "
        "coefficients used here are marked `model_assumption` in the "
        "climate-knowledge registry (see docs/POLICY_ENGINE_V2.md, "
        "docs/SIMULATION_V2.md) and are not scientifically validated figures.",
    ]
    return "\n".join(lines)
