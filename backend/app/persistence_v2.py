"""
Database persistence (Phase 12) for the new registry-based pipeline.

Reuses the EXISTING Scenario/Policy/SimulationRun tables (extended
additively in app/models.py — new nullable columns, nothing removed)
rather than duplicating them, per spec section 19 ("Refactor these
rather than duplicating them"). New child tables
(PolicyInterventionV2, SimulationYearV2) hold the new system's
real-unit allocations and flexible multi-indicator year state, since
the old child tables' fixed columns don't fit the new registry.

Because persisted v2 policies are real rows in the SAME `policies`
table the old AgentOutput/Debate tables already reference, agent
analysis (app/agents_v2.py) can be persisted through those existing
tables with no further schema changes — see persist_agent_debate().

Nothing here runs automatically: per spec section 20 ("Generated
policies should be stored only after they are created for a
scenario"), candidate generation (policy_engine_v2.py) stays stateless
and cheap; these functions are called only when the caller explicitly
wants to save a scenario/chosen candidate/simulation/analysis.
"""
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app import models
from app.climate_knowledge import INTERVENTION_REGISTRY


# ============================================================
# LEGACY-COMPATIBILITY BRIDGE
# ============================================================
# The pre-existing Simulation/Digital-Twin/Comparison pages and their
# backend routes (app/simulation.py, routers/digital_twin.py,
# routers/policies.py's _policy_out) all read specific fixed columns
# on models.Policy (interventions AS a 0-100 "intensity" dict keyed by
# the OLD app/policy_engine.py registry, cost_crore, co2_reduction_pct,
# jobs_created, ...). Rather than forking those routes, every
# V2-generated Policy also gets a best-effort BRIDGE value written into
# those same legacy columns, computed from the candidate's real
# policy_engine_v2 impact data (never invented) — so nothing that reads
# a Policy row through the OLD schema breaks for a NEW-pipeline policy.
# This is a deliberately approximate translation (documented inline),
# not a second source of truth: the ACCURATE numbers live in
# candidate_snapshot / PolicyInterventionV2 / the real simulation, and
# that's what the Simulation/Debate pages read directly. The bridge
# exists only for the handful of things that still key off the old
# columns (see docs/ARCHITECTURE.md, "Legacy-compatibility bridge").

# Reverse of app/copilot.py's OLD_TO_NEW_INTERVENTION map — one
# representative legacy key per new intervention id, where one exists.
# New interventions with no legacy analog (e.g. forest_protection,
# flood_management) simply have no entry and are omitted from the
# bridged `interventions` dict.
NEW_TO_OLD_INTERVENTION = {
    "reforestation": "tree_plantation",
    "solar_expansion": "solar_expansion",
    "wind_energy": "wind_energy",
    "ev_adoption": "ev_adoption",
    "public_transport": "public_transport",
    "metro_expansion": "metro_expansion",
    "rainwater_harvesting": "rainwater_harvesting",
    "wastewater_recycling": "water_recycling",
    "smart_irrigation": "smart_irrigation",
    "waste_segregation": "plastic_ban",
    "recycling": "waste_management",
    "cool_roofs": "green_buildings",
    "battery_storage": "battery_storage",
}

logger = logging.getLogger(__name__)


HEURISTIC_LEGACY_FIELDS = {
    "jobs_created": "Heuristic estimate (spend-scaled placeholder, not a jobs model)",
    "roi_pct": "Heuristic estimate (not a validated ROI model)",
    "citizen_acceptance": "Heuristic estimate (no survey or behavioural model)",
    "score": "Heuristic ordering value (not a validated score)",
}


def _legacy_interventions_dict(candidate: Dict[str, Any]) -> Dict[str, float]:
    """Best-effort NEW-registry allocations -> OLD 0-100 intensity dict (Digital Twin input)."""
    out: Dict[str, float] = {}
    for alloc in candidate.get("allocations", []):
        old_key = NEW_TO_OLD_INTERVENTION.get(alloc["intervention_id"])
        if not old_key:
            continue
        definition = INTERVENTION_REGISTRY.get(alloc["intervention_id"])
        max_qty = definition["max_quantity"] if definition else 0
        intensity = min(100.0, (alloc["quantity"] / max_qty) * 100) if max_qty else 0.0
        out[old_key] = round(max(out.get(old_key, 0.0), intensity), 1)
    return out


def _impact_lookup(candidate: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    lookup = {c["indicator"]: c for c in candidate.get("co_benefits", []) if c}
    primary = candidate.get("primary_impact")
    if primary:
        lookup[primary["indicator"]] = primary
    return lookup


def _pct_change(lookup: Dict[str, Dict[str, Any]], indicator_id: str) -> float:
    entry = lookup.get(indicator_id)
    if not entry or entry.get("percentage_change") is None:
        return 0.0
    return entry["percentage_change"]


def compute_legacy_bridge_fields(candidate: Dict[str, Any]) -> Dict[str, Any]:
    """
    Translates a policy_engine_v2 candidate's REAL impact data into the
    legacy Policy model's specific fields. Every number here traces
    back to the candidate's own `primary_impact`/`co_benefits`/
    `total_cost_crore` — nothing is invented — but several fields (jobs,
    ROI, citizen acceptance) have no V2 equivalent at all, so those are
    explicitly-labeled order-of-magnitude heuristics for DISPLAY
    continuity on legacy-schema pages only, not new calculations meant
    to be relied on. See docs/ARCHITECTURE.md.
    """
    lookup = _impact_lookup(candidate)
    cost = candidate.get("total_cost_crore", 0) or 0
    evaluation = candidate.get("evaluation", {})

    # CO2/AQI are lower-is-better: a negative percentage_change is an
    # improvement, so flip sign for the legacy fields' "reduction/impact" framing.
    co2_reduction_pct = round(max(0.0, -_pct_change(lookup, "co2_mt")), 2)
    aqi_impact = round(-_pct_change(lookup, "aqi"), 2)
    water_impact_pct = round(_pct_change(lookup, "water_availability_pct"), 2)
    gdp_impact_pct = round(_pct_change(lookup, "gdp_billion_usd"), 2)

    renewable_entry = lookup.get("renewable_pct")
    renewable_pct = round(renewable_entry["projected"], 2) if renewable_entry else 0.0

    # Legacy "green_cover_pct" has no exact V2 indicator; forest_cover_pct
    # is the closest equivalent concept.
    forest_entry = lookup.get("forest_cover_pct")
    green_cover_pct = round(forest_entry["projected"], 2) if forest_entry else 0.0

    risk_entries = [
        lookup[k]["percentage_change"]
        for k in ("flood_risk", "heat_risk", "drought_risk")
        if lookup.get(k) and lookup[k].get("percentage_change") is not None
    ]
    avg_risk_change = sum(risk_entries) / len(risk_entries) if risk_entries else 0.0
    disaster_resilience = round(max(0.0, min(100.0, 50 - avg_risk_change)), 2)

    # NOTE: jobs_created / roi_pct / citizen_acceptance / score are HEURISTIC
    # placeholders (see HEURISTIC_LEGACY_FIELDS) — never shown as predictions.
    # No V2 equivalent exists for jobs/ROI/citizen-acceptance — these are
    # explicitly order-of-magnitude, spend-scaled placeholders for the
    # legacy Comparison page's display only, not a modeled figure.
    jobs_created = int(round(cost * 8))
    roi_pct = round(co2_reduction_pct * 2 - (cost / 100 if cost else 0), 2)
    citizen_acceptance = round(max(0.0, min(100.0, 70 - (cost / 20 if cost else 0))), 2)
    capacity = (candidate.get("allocations") and _capacity_hint(candidate)) or 0.5
    implementation_difficulty = round(capacity * 100, 2)

    score = round(
        co2_reduction_pct
        + evaluation.get("co_benefit_count", 0) * 5
        - (cost / 50 if cost else 0),
        2,
    )

    return {
        "interventions": _legacy_interventions_dict(candidate),
        "cost_crore": cost,
        "co2_reduction_pct": co2_reduction_pct,
        "aqi_impact": aqi_impact,
        "water_impact_pct": water_impact_pct,
        "jobs_created": jobs_created,
        "gdp_impact_pct": gdp_impact_pct,
        "roi_pct": roi_pct,
        "renewable_pct": renewable_pct,
        "green_cover_pct": green_cover_pct,
        "citizen_acceptance": citizen_acceptance,
        "implementation_difficulty": implementation_difficulty,
        "disaster_resilience": disaster_resilience,
        "score": score,
    }


def _capacity_hint(candidate: Dict[str, Any]) -> float:
    loads = []
    for alloc in candidate.get("allocations", []):
        definition = INTERVENTION_REGISTRY.get(alloc.get("intervention_id"))
        if not definition or not definition["max_quantity"]:
            continue
        loads.append(alloc["quantity"] / definition["max_quantity"])
    return sum(loads) / len(loads) if loads else 0.5


def _resolve_city_id(db: Session, location: Optional[str]) -> str:
    """
    Best-effort match of a free-text location to an existing City row;
    falls back to the demo Pune city (always seeded), then to any
    existing city, since Scenario.city_id is a required column shared
    with the legacy system.
    """
    if location:
        match = (
            db.query(models.City)
            .filter(models.City.name.ilike(location.strip()))
            .first()
        )
        if match:
            return match.id

    pune = db.query(models.City).filter(models.City.name == "Pune").first()
    if pune:
        return pune.id

    any_city = db.query(models.City).first()
    if any_city:
        return any_city.id

    fallback = models.City(name=location or "Unknown", is_demo_data=True)
    db.add(fallback)
    db.flush()
    return fallback.id


def create_scenario_from_requirement(
    db: Session,
    requirement: Dict[str, Any],
    name: Optional[str] = None,
    user_id: Optional[str] = None,
) -> models.Scenario:
    """Persists a Copilot structured_requirement as a Scenario row (source='v2')."""
    goal = requirement.get("goal") or {}
    budget = requirement.get("budget") or {}

    scenario = models.Scenario(
        user_id=user_id,
        city_id=_resolve_city_id(db, requirement.get("location")),
        name=name or f"{requirement.get('domain', 'climate')} scenario",
        goal=f"{goal.get('action', '')} {goal.get('indicator', '')}".strip(),
        target_pct=goal.get("target_value") if goal.get("target_unit") == "percent" else None,
        budget_crore=budget.get("value"),
        end_year=requirement.get("deadline") or 2035,
        interventions={},
        constraints=requirement.get("constraints") or [],
        source="v2",
        domain=requirement.get("domain"),
        target_indicator=goal.get("indicator"),
        target_value=goal.get("target_value"),
        target_unit=goal.get("target_unit"),
        deadline=requirement.get("deadline"),
        requested_interventions=requirement.get("requested_interventions") or [],
        unsupported_requests=requirement.get("unsupported_requests") or [],
        structured_requirement=requirement,
    )
    db.add(scenario)
    db.commit()
    db.refresh(scenario)
    return scenario


def persist_candidate_as_policy(
    db: Session,
    scenario_id: str,
    candidate: Dict[str, Any],
    rank: int = 1,
    requirement: Optional[Dict[str, Any]] = None,
) -> models.Policy:
    """
    Persists ONE chosen policy_engine_v2 candidate as a Policy +
    PolicyInterventionV2 rows. Also writes the legacy-compatibility
    bridge fields (see compute_legacy_bridge_fields above) so every
    pre-existing page/route that reads a Policy through the OLD schema
    keeps working for this V2-generated policy unmodified.
    """
    evaluation = candidate.get("evaluation", {})
    bridge = compute_legacy_bridge_fields(candidate)

    policy = models.Policy(
        scenario_id=scenario_id,
        name=candidate.get("name", "Untitled Policy"),
        description=candidate.get("description", ""),
        interventions=bridge["interventions"],
        cost_crore=bridge["cost_crore"],
        co2_reduction_pct=bridge["co2_reduction_pct"],
        aqi_impact=bridge["aqi_impact"],
        water_impact_pct=bridge["water_impact_pct"],
        jobs_created=bridge["jobs_created"],
        gdp_impact_pct=bridge["gdp_impact_pct"],
        roi_pct=bridge["roi_pct"],
        renewable_pct=bridge["renewable_pct"],
        green_cover_pct=bridge["green_cover_pct"],
        citizen_acceptance=bridge["citizen_acceptance"],
        implementation_difficulty=bridge["implementation_difficulty"],
        disaster_resilience=bridge["disaster_resilience"],
        rank=rank,
        score=bridge["score"],
        from_prompt=True,
        source="v2",
        strategy=candidate.get("strategy"),
        feasible=candidate.get("feasible"),
        candidate_snapshot=candidate,
    )
    db.add(policy)
    db.flush()

    # The persisted snapshot carries the real DB id and the implementation plan
    # derived from THIS policy's interventions (deterministic; no model call needed).
    from app.implementation_planner import build_implementation_plan

    snapshot = dict(candidate)
    snapshot["policy_id"] = policy.id
    if requirement:
        snapshot["structured_requirement"] = requirement
        snapshot["location"] = requirement.get("location")
    try:
        snapshot["implementation_plan"] = build_implementation_plan(snapshot)
    except Exception:
        logger.exception("Implementation plan generation failed for policy %s", policy.id)
        snapshot["implementation_plan"] = None
    policy.candidate_snapshot = snapshot

    for alloc in candidate.get("allocations", []):
        db.add(
            models.PolicyInterventionV2(
                policy_id=policy.id,
                intervention_id=alloc["intervention_id"],
                quantity=alloc["quantity"],
                unit=alloc.get("unit", ""),
                cost_crore=alloc.get("cost_crore", 0),
            )
        )

    db.commit()
    db.refresh(policy)
    return policy


def get_policy_allocations(db: Session, policy_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(models.PolicyInterventionV2)
        .filter(models.PolicyInterventionV2.policy_id == policy_id)
        .all()
    )
    return [
        {
            "intervention_id": r.intervention_id,
            "quantity": r.quantity,
            "unit": r.unit,
            "cost_crore": r.cost_crore,
        }
        for r in rows
    ]


def persist_simulation(
    db: Session,
    scenario_id: str,
    policy_id: str,
    timeline: List[Dict[str, Any]],
    start_year: int,
    num_years: int,
    deadline: Optional[int] = None,
) -> models.SimulationRun:
    """Persists a full simulation_v2 timeline as a SimulationRun + SimulationYearV2 rows."""
    run = models.SimulationRun(
        scenario_id=scenario_id,
        policy_id=policy_id,
        status="completed",
        source="v2",
        start_year=start_year,
        num_years=num_years,
        deadline=deadline,
    )
    db.add(run)
    db.flush()

    for year_state in timeline:
        year = year_state["year"]
        state = {k: v for k, v in year_state.items() if k != "year"}
        db.add(
            models.SimulationYearV2(
                simulation_run_id=run.id,
                year=year,
                state=state,
            )
        )

    db.commit()
    db.refresh(run)
    return run


def get_simulation_timeline(db: Session, simulation_run_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(models.SimulationYearV2)
        .filter(models.SimulationYearV2.simulation_run_id == simulation_run_id)
        .order_by(models.SimulationYearV2.year)
        .all()
    )
    return [{"year": r.year, **(r.state or {})} for r in rows]


def persist_agent_debate(
    db: Session,
    policy_id: str,
    simulation_run_id: Optional[str],
    debate_result: Dict[str, Any],
) -> models.Debate:
    """
    Persists app/agents_v2.py's run_agent_debate() output through the
    EXISTING AgentOutput/Debate/DebateMessage tables — no schema
    changes needed, since a v2 Policy is a real row in the shared
    `policies` table these tables already reference.
    """
    for agent_output in debate_result.get("agent_outputs", []):
        db.add(
            models.AgentOutput(
                simulation_run_id=simulation_run_id,
                policy_id=policy_id,
                agent_name=agent_output["agent"],
                recommendation=agent_output.get("recommendation", ""),
                reasoning="",
                metrics=agent_output.get("metrics", {}),
                risks=agent_output.get("risks", []),
                confidence=agent_output.get("confidence", 0.8),
            )
        )

    synthesis = debate_result.get("synthesis", {})
    db.add(
        models.AgentOutput(
            simulation_run_id=simulation_run_id,
            policy_id=policy_id,
            agent_name="Policy Synthesizer",
            recommendation=synthesis.get("recommendation", ""),
            reasoning=synthesis.get("reasoning", ""),
            metrics={"trade_offs": synthesis.get("trade_offs", [])},
            risks=synthesis.get("risks", []),
            confidence=synthesis.get("confidence", 0.8),
        )
    )

    debate = models.Debate(
        policy_id=policy_id,
        topic=debate_result.get("topic") or "",
        final_recommendation=synthesis.get("recommendation", ""),
        coordinator_confidence=synthesis.get("confidence", 0.8),
    )
    db.add(debate)
    db.flush()

    for message in debate_result.get("messages", []):
        db.add(
            models.DebateMessage(
                debate_id=debate.id,
                agent_name=message["agent_name"],
                message=message["message"],
                confidence=message.get("confidence", 0.8),
                sequence=message.get("sequence", 0),
            )
        )

    db.commit()
    db.refresh(debate)
    return debate


def get_scenario(db: Session, scenario_id: str) -> Optional[models.Scenario]:
    return db.get(models.Scenario, scenario_id)


def list_policies_for_scenario(db: Session, scenario_id: str) -> List[models.Policy]:
    return (
        db.query(models.Policy)
        .filter(models.Policy.scenario_id == scenario_id)
        .order_by(models.Policy.created_at)
        .all()
    )


def get_policy(db: Session, policy_id: str) -> Optional[models.Policy]:
    return db.get(models.Policy, policy_id)


def get_latest_simulation_for_policy(
    db: Session, policy_id: str
) -> Optional[models.SimulationRun]:
    return (
        db.query(models.SimulationRun)
        .filter(models.SimulationRun.policy_id == policy_id)
        .order_by(models.SimulationRun.started_at.desc())
        .first()
    )


def generate_and_save_policies(
    db: Session,
    scenario_id: str,
    requirement: Dict[str, Any],
    num_candidates: int = 8,
) -> Dict[str, Any]:
    """
    ONE authoritative policy-generation call for the integrated flow:
    generate_candidate_policies() (app/policy_engine_v2.py — dynamic,
    deduplicated, no hidden score) then immediately persist EVERY
    candidate as a real Policy row (ranked in generation order), so
    the existing Policy Designer page's "generate -> see N cards ->
    pick one" UX keeps working exactly as before, just backed by the
    new engine. Any previously-generated v2 policies for this scenario
    are cleared first, so re-generating doesn't accumulate duplicates
    across repeated clicks.

    Returns {"supported": bool, "reason"?: str, "policies": [...],
    "note"?: str} — `note` is set when fewer than 6 genuinely distinct
    policies were available (spec: never fabricate alternatives to
    hit a target count).
    """
    from app.policy_engine_v2 import generate_candidate_policies

    result = generate_candidate_policies(requirement, num_candidates=num_candidates)
    if not result.get("supported"):
        return {"supported": False, "reason": result.get("reason"), "policies": []}

    # Clear this scenario's previously-generated v2 policies so
    # re-clicking "Generate policies" replaces rather than accumulates.
    old_ids = [
        p.id
        for p in db.query(models.Policy)
        .filter(models.Policy.scenario_id == scenario_id, models.Policy.source == "v2")
        .all()
    ]
    if old_ids:
        db.query(models.PolicyInterventionV2).filter(
            models.PolicyInterventionV2.policy_id.in_(old_ids)
        ).delete(synchronize_session=False)
        db.query(models.Policy).filter(models.Policy.id.in_(old_ids)).delete(
            synchronize_session=False
        )
        db.commit()

    candidates = result.get("candidates", [])
    policies = [
        persist_candidate_as_policy(
            db,
            scenario_id,
            candidate,
            rank=(candidate.get("ranking") or {}).get("rank", i + 1),
            requirement=requirement,
        )
        for i, candidate in enumerate(candidates)
    ]

    response: Dict[str, Any] = {"supported": True, "policies": policies}
    if len(policies) < 6:
        response["note"] = (
            f"Only {len(policies)} genuinely distinct policy option"
            f"{'s' if len(policies) != 1 else ''} were available for this "
            "request's domain and constraints — showing all of them rather "
            "than fabricating additional alternatives."
        )
    return response
