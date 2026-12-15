"""
Multi-agent analysis (Phase 11) for the new climate-knowledge pipeline.

Reuses the existing app/agents.py ARCHITECTURE — deterministic
rule-based "agents" each producing a structured
{agent, recommendation, metrics, risks, confidence}, aggregated by a
synthesizer into a debate-style message list — applied to the new
domains/indicators instead of the old CO2-centric ones, with the
roles named in the project brief:

    Climate Agent      -> emissions, climate indicators
    Ecology Agent       -> forests, biodiversity, ecosystems
    Water Agent          -> water security, groundwater, drought
    Disaster Agent       -> flood, drought, heat risk
    Economic Agent       -> cost, GDP, employment
    Social Agent          -> implementation load / accessibility concerns
    Policy Synthesizer   -> combines findings, explains trade-offs,
                             produces the final structured analysis

Every agent reads ONLY from a candidate policy's own
`evaluate_policy()`/`target_status` output (app/policy_engine_v2.py)
and its simulated timeline (app/simulation_v2/engine.py) — never
invents a number. Kept stateless (no DB writes), matching
policy_engine_v2.py and simulation_v2/ — see docs/AGENTS_V2.md for
what persistence (the existing AgentOutput/Debate tables, which are
foreign-keyed to the OLD Policy table) would need before this could
write to them.
"""
import json
import logging
import re
import time
import uuid
from difflib import SequenceMatcher
from contextvars import ContextVar, copy_context
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Literal, Optional, TypedDict

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.climate_knowledge import BASELINE, INDICATOR_REGISTRY, INTERVENTION_REGISTRY

logger = logging.getLogger(__name__)


def _trend(timeline: List[Dict[str, Any]], indicator_id: str) -> Optional[Dict[str, Any]]:
    """Baseline (year 0) vs final (last simulated year) for one indicator."""
    if not timeline or indicator_id not in INDICATOR_REGISTRY:
        return None
    baseline = timeline[0].get(indicator_id)
    final = timeline[-1].get(indicator_id)
    if baseline is None or final is None:
        return None

    absolute_change = round(final - baseline, 4)
    percentage_change = round(absolute_change / baseline * 100, 2) if baseline else None
    lower_is_better = INDICATOR_REGISTRY[indicator_id]["direction"] == "lower_is_better"

    if absolute_change == 0:
        direction = "unchanged"
    elif (absolute_change < 0) == lower_is_better:
        direction = "improved"
    else:
        direction = "worsened"

    return {
        "indicator": indicator_id,
        "baseline": round(baseline, 4),
        "final": round(final, 4),
        "absolute_change": absolute_change,
        "percentage_change": percentage_change,
        "direction": direction,
    }


def _relevant_trends(
    timeline: List[Dict[str, Any]], indicator_ids: List[str]
) -> Dict[str, Dict[str, Any]]:
    trends = {}
    for indicator_id in indicator_ids:
        trend = _trend(timeline, indicator_id)
        if trend:
            trends[indicator_id] = trend
    return trends


def _worsened_risks(trends: Dict[str, Dict[str, Any]]) -> List[str]:
    return [
        f"{t['indicator']} trending worse ({t['percentage_change']}% over the simulated period)"
        for t in trends.values()
        if t["direction"] == "worsened"
    ]


# ============================================================
# DOMAIN AGENTS
# ============================================================

def climate_agent(candidate: Dict[str, Any], timeline: List[Dict[str, Any]]) -> Dict[str, Any]:
    trends = _relevant_trends(timeline, ["co2_mt", "transport_emissions", "temperature_c"])
    co2 = trends.get("co2_mt")
    recommendation = (
        f"CO2 is projected to move from {co2['baseline']} to {co2['final']} Mt/year "
        f"({co2['percentage_change']}%) — {co2['direction']}."
        if co2
        else "This policy has no projected direct effect on CO2 emissions."
    )
    return {
        "agent": "Climate Agent",
        "recommendation": recommendation,
        "metrics": trends,
        "risks": _worsened_risks(trends),
        "confidence": 0.85 if trends else 0.4,
    }


def ecology_agent(candidate: Dict[str, Any], timeline: List[Dict[str, Any]]) -> Dict[str, Any]:
    trends = _relevant_trends(
        timeline,
        ["forest_cover_pct", "forest_loss_ha", "biodiversity_index", "carbon_sequestration"],
    )
    parts = [
        f"{t['indicator']} {t['direction']} ({t['baseline']} -> {t['final']})"
        for t in trends.values()
    ]
    recommendation = (
        "Ecological trajectory: " + "; ".join(parts) + "."
        if parts
        else "This policy has no projected direct effect on forest/biodiversity indicators."
    )
    return {
        "agent": "Ecology Agent",
        "recommendation": recommendation,
        "metrics": trends,
        "risks": _worsened_risks(trends),
        "confidence": 0.83 if trends else 0.4,
    }


def water_agent(candidate: Dict[str, Any], timeline: List[Dict[str, Any]]) -> Dict[str, Any]:
    trends = _relevant_trends(
        timeline, ["water_availability_pct", "groundwater_level", "drought_risk"]
    )
    availability = trends.get("water_availability_pct")
    recommendation = (
        f"Water availability projected at {availability['final']}% by the end of the "
        f"simulated period ({availability['direction']})."
        if availability
        else "This policy has no projected direct effect on water availability."
    )
    return {
        "agent": "Water Agent",
        "recommendation": recommendation,
        "metrics": trends,
        "risks": _worsened_risks(trends),
        "confidence": 0.8 if trends else 0.4,
    }


def disaster_agent(candidate: Dict[str, Any], timeline: List[Dict[str, Any]]) -> Dict[str, Any]:
    trends = _relevant_trends(timeline, ["flood_risk", "drought_risk", "heat_risk"])
    parts = [f"{t['indicator']}: {t['baseline']} -> {t['final']}" for t in trends.values()]
    recommendation = (
        "Disaster risk trajectory — " + "; ".join(parts) + "."
        if parts
        else "This policy has no projected direct effect on disaster-risk indicators."
    )
    return {
        "agent": "Disaster Agent",
        "recommendation": recommendation,
        "metrics": trends,
        "risks": _worsened_risks(trends),
        "confidence": 0.78 if trends else 0.4,
    }


def economic_agent(candidate: Dict[str, Any], timeline: List[Dict[str, Any]]) -> Dict[str, Any]:
    trends = _relevant_trends(timeline, ["gdp_billion_usd", "employment_index"])
    cost = candidate.get("total_cost_crore", 0)
    recommendation = (
        f"Estimated cost ₹{cost:,.1f} crore. "
        + ("; ".join(
            f"{t['indicator']} {t['direction']} ({t['percentage_change']}%)" for t in trends.values()
        ) or "No direct GDP/employment effect modeled beyond background growth.")
    )
    risks = _worsened_risks(trends)
    if cost > 1000:
        risks.append("High capital cost — budget overrun risk for large infrastructure components")
    return {
        "agent": "Economic Agent",
        "recommendation": recommendation,
        "metrics": {**trends, "cost_crore": cost},
        "risks": risks,
        "confidence": 0.77,
    }


def social_agent(candidate: Dict[str, Any], timeline: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    No citizen-survey data exists in this system, so "social impact" is
    approximated from real allocation data: how much of each
    intervention's max feasible capacity this policy uses (a proxy for
    implementation scale/complexity), and any validation issues already
    raised by policy_engine_v2.validate_policy(). This is a heuristic
    interpretation of real numbers, not an invented citizen-acceptance
    figure.
    """
    allocations = candidate.get("allocations", [])
    loads = []
    for alloc in allocations:
        definition = INTERVENTION_REGISTRY.get(alloc.get("intervention_id"))
        if not definition or not definition["max_quantity"]:
            continue
        loads.append(alloc["quantity"] / definition["max_quantity"])

    avg_load = round(sum(loads) / len(loads), 2) if loads else 0.0
    issues = (candidate.get("validation") or {}).get("issues", [])

    if avg_load >= 0.7:
        scale_note = "large-scale rollout relative to what's feasible for these interventions"
    elif avg_load >= 0.3:
        scale_note = "moderate-scale rollout"
    else:
        scale_note = "modest-scale rollout"

    return {
        "agent": "Social Agent",
        "recommendation": (
            f"This is a {scale_note} (using {avg_load*100:.0f}% of max feasible "
            "capacity on average across its interventions)."
        ),
        "metrics": {"avg_capacity_utilization": avg_load},
        "risks": (
            ["Large-scale rollout may face implementation/accessibility friction"]
            if avg_load >= 0.7
            else []
        ) + list(issues),
        "confidence": 0.65 if loads else 0.3,
    }


DOMAIN_AGENT_FUNCS = [
    climate_agent,
    ecology_agent,
    water_agent,
    disaster_agent,
    economic_agent,
    social_agent,
]


def run_domain_agents(
    candidate: Dict[str, Any], timeline: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    return [fn(candidate, timeline) for fn in DOMAIN_AGENT_FUNCS]


# ============================================================
# POLICY SYNTHESIZER
# ============================================================

def policy_synthesizer(
    candidate: Dict[str, Any],
    agent_outputs: List[Dict[str, Any]],
    topic: Optional[str] = None,
    impact: Optional[Dict[str, Any]] = None,
    tradeoffs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Combines the domain agents' findings with the policy's evaluation
    into one structured analysis. Never invents a number.

    When `impact` (app/impact_engine_v2.py) and `tradeoffs`
    (app/tradeoff_engine.py) are provided — i.e. this candidate has
    already been simulated — they are the AUTHORITATIVE source (real
    simulated baseline/projected/target_status, real benefits/costs/
    risks), taking precedence over the candidate's own `evaluation`
    field, which is only the fast pre-simulation estimate from
    app/policy_engine_v2.py. Falls back to that estimate when no
    simulation has been run yet.
    """
    all_risks = [r for out in agent_outputs for r in out.get("risks", [])]
    avg_confidence = (
        sum(o["confidence"] for o in agent_outputs) / len(agent_outputs)
        if agent_outputs
        else 0.5
    )
    evaluation = candidate.get("evaluation", {})

    if tradeoffs:
        trade_offs = list(tradeoffs.get("trade_offs", []))
        all_risks = all_risks + tradeoffs.get("risks", {}).get(
            "environmental_side_effects", []
        ) + tradeoffs.get("risks", {}).get("social_economic_concerns", [])
    else:
        trade_offs = []
        if evaluation.get("cost_crore", 0) > 1000:
            trade_offs.append("High capital cost vs. the projected environmental/co-benefit gains")
        if evaluation.get("negative_side_effect_count", 0) > 0:
            trade_offs.append(
                "Some co-benefit indicators move the wrong way alongside the primary "
                f"effect: {', '.join(evaluation.get('negative_side_effect_indicators', []))}"
            )
        if evaluation.get("target_achievement") == "projected_target_not_achieved":
            trade_offs.append(
                "This policy alone does not project to reach the stated target — "
                "consider combining with another candidate or increasing budget"
            )
        if not trade_offs:
            trade_offs.append("No major trade-offs detected among the modeled indicators")

    if impact and impact.get("target_impact"):
        target_impact = impact["target_impact"]
        target_achievement = target_impact.get("target_status", "no explicit target set")
        cost_crore = tradeoffs["costs"]["financial_cost_crore"] if tradeoffs else evaluation.get("cost_crore", 0)
        co_benefit_indicators = [c["indicator"] for c in impact.get("improved_co_benefits", [])]
        co_benefit_count = len(co_benefit_indicators)
    else:
        target_achievement = evaluation.get("target_achievement", "no explicit target set")
        cost_crore = evaluation.get("cost_crore", 0)
        co_benefit_indicators = evaluation.get("co_benefit_indicators", [])
        co_benefit_count = evaluation.get("co_benefit_count", 0)

    topic_clause = f' on "{topic}"' if topic else ""
    final_recommendation = (
        f"On the question{topic_clause}, policy '{candidate.get('name')}' "
        f"({candidate.get('strategy')}) is projected to be "
        f"{target_achievement}, "
        f"at a cost of ₹{cost_crore:,.1f} crore, with "
        f"{co_benefit_count} indicator(s) improving as co-benefits "
        f"({', '.join(co_benefit_indicators) or 'none'})."
    )

    return {
        "agent": "Policy Synthesizer",
        "topic": topic,
        "recommendation": final_recommendation,
        "reasoning": (
            "Aggregated the domain agents' projected trends with the policy's "
            + ("simulated impact and trade-off analysis" if impact else "pre-simulation evaluation")
            + (f' with respect to "{topic}"' if topic else "")
            + "."
        ),
        "risks": list(dict.fromkeys(all_risks)),
        "trade_offs": trade_offs,
        "confidence": round(avg_confidence, 2),
        "feasibility": evaluation.get("feasibility"),
        "target_achievement": target_achievement,
        "benefits": tradeoffs.get("benefits") if tradeoffs else None,
        "costs": tradeoffs.get("costs") if tradeoffs else None,
    }


def run_agent_debate(
    candidate: Dict[str, Any],
    timeline: List[Dict[str, Any]],
    topic: Optional[str] = None,
    impact: Optional[Dict[str, Any]] = None,
    tradeoffs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Full analysis: domain agents -> synthesizer -> debate-style message list."""
    agent_outputs = run_domain_agents(candidate, timeline)
    synthesis = policy_synthesizer(
        candidate, agent_outputs, topic=topic, impact=impact, tradeoffs=tradeoffs
    )

    topic_prefix = f'Re "{topic}": ' if topic else ""
    messages = []
    for i, out in enumerate(agent_outputs):
        messages.append({
            "sequence": i,
            "agent_name": out["agent"],
            "message": topic_prefix + out["recommendation"] + (
                f" Risk: {out['risks'][0]}" if out.get("risks") else ""
            ),
            "confidence": out["confidence"],
        })
    messages.append({
        "sequence": len(messages),
        "agent_name": "Policy Synthesizer",
        "message": synthesis["recommendation"],
        "confidence": synthesis["confidence"],
    })

    return {
        "agent_outputs": agent_outputs,
        "synthesis": synthesis,
        "messages": messages,
        "topic": topic,
    }


# ============================================================
# DEBATE — coordinator -> domain agents (LLM) -> cross-challenge
#          -> evidence validation -> synthesis
# ============================================================
#
# The deterministic layer above (and simulation_v2 / policy_engine_v2) is the
# EVIDENCE LAYER: every number an agent may use is computed there by plain code
# and handed to the agents as numbered facts. LLM agents only interpret,
# argue and challenge; they never produce simulation numbers. A deterministic
# validator then checks every claim against those facts before the synthesizer
# is allowed to use it.
#
# Each debate gets its own DebateState dict (no module-level mutable state).
# Debate uses the fast deterministic evidence review by default; local Ollama
# reviews are opt-in. Numeric evidence and simulations remain deterministic.

POSITIONS = ("supportive", "concerned", "neutral", "mixed")
MAX_PARALLEL_LLM = 1
MIN_AGENTS, MAX_AGENTS = 1, 7
DEBATE_TIMEOUT_SECONDS = 240
DEFAULT_QUESTION = "What problems could each area face when implementing this policy, and should the authority choose it?"
_DEBATE_DEADLINE: ContextVar[Optional[float]] = ContextVar("debate_deadline", default=None)
_DEBATE_PROVIDER: ContextVar[str] = ContextVar("debate_provider", default="ollama")

AGENTS: Dict[str, Dict[str, Any]] = {
    "waste": {"name": "Waste Management Agent", "icon": "♻️",
              "focus": "Assess collection, source separation, sorting, processing capacity, contamination, and recovered-material handling.",
              "indicators": ["waste_tonnes", "recycled_tonnes", "segregated_households"]},
    "climate": {"name": "Climate Agent", "icon": "🌍",
                "focus": "Assess carbon sequestration, greenhouse gas emissions, temperature, and climate objectives.",
                "indicators": ["co2_mt", "transport_emissions", "carbon_sequestration", "renewable_pct", "temperature_c", "energy_demand"]},
    "ecology": {"name": "Ecology Agent", "icon": "🌳",
                "focus": "Assess forest cover, annual forest loss, biodiversity, habitat, and ecological consequences.",
                "indicators": ["forest_cover_pct", "forest_loss_ha", "biodiversity_index", "carbon_sequestration"]},
    "water": {"name": "Water Agent", "icon": "💧",
                "focus": "Assess water availability, groundwater, drought risk, and water-related trade-offs.",
                "indicators": ["water_availability_pct", "groundwater_level", "drought_risk"]},
    "economy": {"name": "Economy Agent", "icon": "⚙️",
                "focus": "Assess budget use, cost effectiveness, opportunity costs, employment, and implementation costs.",
                "indicators": ["gdp_billion_usd", "employment_index"]},
    "social": {"name": "Social Agent", "icon": "👥",
                "focus": "Assess public health, livelihoods, equity, displacement risks, and community effects.",
                "indicators": ["aqi", "pm25", "waste_tonnes"]},
    "disaster": {"name": "Disaster Agent", "icon": "🛟",
                "focus": "Assess disaster exposure, resilience, flood or drought risk, and emergency implications.",
                "indicators": ["flood_risk", "drought_risk", "heat_risk"]},
}
AGENT_ORDER = ["waste", "climate", "ecology", "water", "economy", "social", "disaster"]

INTERVENTION_EXPERTS = {
    "waste_segregation": ("waste", "economy", "social"),
    "recycling": ("waste", "economy", "social"),
    "solar_expansion": ("climate", "economy"),
    "wind_energy": ("climate", "economy", "ecology", "social"),
    "battery_storage": ("climate", "economy"),
    "ev_adoption": ("climate", "economy", "social"),
    "public_transport": ("climate", "economy", "social"),
    "metro_expansion": ("climate", "economy", "social"),
    "flood_management": ("water", "disaster", "economy", "social"),
    "heat_action_plan": ("disaster", "social", "economy"),
    "forest_fire_prevention": ("ecology", "disaster", "economy", "social"),
    "rainwater_harvesting": ("water", "economy", "social"),
    "wastewater_recycling": ("water", "economy", "social"),
    "smart_irrigation": ("water", "economy"),
    "reforestation": ("ecology", "climate", "water", "economy", "social"),
    "forest_protection": ("ecology", "climate", "economy", "social"),
    "urban_tree_planting": ("ecology", "climate", "social", "economy"),
    "habitat_restoration": ("ecology", "water", "economy", "social"),
    "protected_areas": ("ecology", "economy", "social"),
    "cool_roofs": ("disaster", "climate", "social", "economy"),
}

QUESTION_TAGS = {
    "target": ("achieve", "target", "realistic", "reach", "goal", "enough", "gap", "meet"),
    "cost": ("afford", "cost", "budget", "expensive", "cheap", "money", "fund", "price", "invest", "pay"),
    "water": ("water", "drought", "groundwater", "irrigation", "rain"),
    "environment": ("environment", "benefit", "biodiversity", "carbon", "ecolog", "forest", "nature", "wildlife",
                    "emission", "climate", "temperature", "heat", "air"),
    "risk": ("risk", "implement", "implementation issue", "problem", "barrier", "obstacle", "face", "fail", "challenge", "difficult", "feasib", "deliver", "enforce"),
    "compare": ("another", "alternative", "better", "instead", "compare", "versus", "other polic", "rather than"),
    "adversarial": ("not choose", "why not", "shouldn't", "should not", "weakness", "downside", "against",
                    "drawback", "problem with", "reject", "wrong with"),
    "social": ("people", "community", "communities", "citizen", "adoption", "social", "jobs", "livelihood", "public"),
}
TAG_AGENT_WEIGHTS = {
    "cost": {"economy": 3, "social": 1},
    "water": {"water": 3, "ecology": 2, "climate": 1},
    "environment": {"climate": 2, "ecology": 3, "water": 1, "disaster": 1},
    "target": {"economy": 1},
    "risk": {"social": 2, "economy": 2, "disaster": 2},
    "compare": {"economy": 2, "ecology": 2, "climate": 1},
    "adversarial": {"economy": 2, "social": 1},
    "social": {"social": 3},
}
TAG_REASON = {
    "cost": "your question is about cost or affordability",
    "water": "your question is about water",
    "environment": "your question is about environmental effects",
    "target": "your question is about reaching the target",
    "risk": "your question is about risks or delivery",
    "compare": "your question compares policies",
    "adversarial": "your question asks for weaknesses, so critics are added",
    "social": "your question is about people and communities",
}
SUGGESTED_QUESTIONS = [
    DEFAULT_QUESTION,
    "Can this policy realistically achieve the target within the modelled horizon?",
    "What are the environmental trade-offs?",
    "Could this policy worsen water stress?",
    "What are the main implementation risks?",
    "What are the social and economic consequences?",
]

KIND_LABEL = {
    "user_input": "your input", "policy_input": "policy setting", "baseline_data": "model baseline",
    "policy_effect": "modelled estimate", "simulation": "modelled estimate",
    "background_trend": "background trend (modelled)", "model_logic": "model assumption",
    "planning_assumption": "planning assumption (verify locally)",
    "alternative": "other policy (modelled)", "unavailable": "not available",
}
OVERCLAIM = re.compile(r"\b(guarantee[ds]?|proven|proves?|definitely|certainly will|will eliminate|will end|no doubt)\b", re.I)
ATTRIBUTION = re.compile(r"\b(this policy|the policy|the plan|it)\b[^.]{0,40}\b(reduces?|lowers?|cuts?|increases?|raises?|improves?|causes?|drives?|delivers?)\b", re.I)


class DebateState(TypedDict, total=False):
    """Everything one debate knows. Created per run and passed through the graph."""
    debate_id: str
    user_question: str
    selected_policy: Dict[str, Any]
    original_goal: str
    candidate: Dict[str, Any]
    timeline: List[Dict[str, Any]]
    requirements: Dict[str, Any]
    simulation_data: Dict[str, Any]
    canonical_metrics: List[Dict[str, Any]]
    metric_conflicts: List[Dict[str, Any]]
    selected_agents: List[Dict[str, Any]]
    assessments: List[Dict[str, Any]]
    challenges: List[Dict[str, Any]]
    challenge_responses: List[Dict[str, Any]]
    round_1_arguments: List[Dict[str, Any]]
    round_2_arguments: List[Dict[str, Any]]
    validated_claims: List[Dict[str, Any]]
    final_synthesis: Dict[str, Any]
    coordinator: Dict[str, Any]
    comparison: Optional[Dict[str, Any]]
    notes: List[str]
    status: str
    llm_ok: bool
    fatal_error: Dict[str, Any]
    scenario_ctx: Dict[str, Any]
    tradeoffs: Optional[Dict[str, Any]]
    question: str
    result: Dict[str, Any]
    stage_durations: Dict[str, float]
    deadline_monotonic: float


class DebateGraphState(TypedDict, total=False):
    """State passed between the bounded LangGraph debate stages."""
    candidate: Dict[str, Any]
    timeline: List[Dict[str, Any]]
    question: str
    scenario_ctx: Dict[str, Any]
    tradeoffs: Optional[Dict[str, Any]]
    debate_id: str
    pack: Dict[str, Any]
    briefing: Dict[str, Any]
    state: DebateState
    plan: Dict[str, Any]
    llm_ok: bool
    round_1: List[Dict[str, Any]]
    round_2: List[Dict[str, Any]]
    validated: List[Dict[str, Any]]
    summary: Dict[str, int]
    consensus: Dict[str, Any]
    synthesis: Dict[str, Any]
    removed: List[Dict[str, str]]
    result: Dict[str, Any]


def _agents_for_indicator(indicator_id: str) -> List[str]:
    return [k for k in AGENT_ORDER if indicator_id in AGENTS[k]["indicators"]]


def _readable(text: Any) -> Any:
    """Replace internal ids (forest_loss_ha, ev_adoption...) with readable names."""
    if not isinstance(text, str):
        return text
    for ident, definition in INDICATOR_REGISTRY.items():
        text = re.sub(rf"\b{re.escape(ident)}\b", definition["name"].lower(), text)
    for ident, definition in INTERVENTION_REGISTRY.items():
        text = re.sub(rf"\b{re.escape(ident)}\b", definition["name"].lower(), text)
    return text


# ------------------------------------------------------------
# EVIDENCE LAYER
# ------------------------------------------------------------

def _delta_phrase(delta: float, unit: str, base: Optional[float]) -> str:
    from app.implementation_planner import _change_text

    if not delta:
        return "no change"
    return _change_text({"absolute_change": delta, "unit": unit,
                         "percentage_change": (delta / base * 100) if base else None}) or "no change"


def target_gap_info(candidate: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    The five target numbers, kept apart (spec flaw 5): starting level (baseline),
    target level, target gap, modelled improvement, share of the gap closed.
      gap          = |target level - starting level|
      gap closed % = modelled improvement / gap x 100
    Returns None when no usable numeric target exists.
    """
    indicator = candidate.get("target_indicator")
    value = candidate.get("target")
    status = (candidate.get("target_status") or {}).get("target_status")
    if not indicator or indicator not in INDICATOR_REGISTRY or value is None or status == "target_unit_incompatible":
        return None
    base = (BASELINE.get(indicator) or {}).get("value")
    if base is None:
        return None
    direction = candidate.get("target_direction")
    wants_down = direction in ("decrease", "below", "at_most")
    if candidate.get("target_unit") == "percent":
        gap = base * value / 100
        level = base - gap if wants_down else base + gap
    else:
        level = value
        gap = abs(base - level)
    primary = candidate.get("primary_impact")
    projected = primary["projected"] if primary else base
    improvement = max(0.0, (base - projected) if wants_down else (projected - base))
    closed = 100.0 if gap == 0 else improvement / gap * 100
    unit = INDICATOR_REGISTRY[indicator]["unit"]
    return {"indicator": indicator, "name": INDICATOR_REGISTRY[indicator]["name"], "unit": unit,
            "baseline": base, "target_level": level, "gap": gap, "improvement": improvement,
            "projected": projected, "gap_closed_pct": closed, "wants_down": wants_down}


def _implementation_difficulty(allocations: List[Dict[str, Any]]) -> Dict[str, Any]:
    from app.tradeoff_engine import _risks

    risks = _risks(allocations, [], [])
    return {"level": risks["implementation_difficulty"], "capacity_utilization": risks["capacity_utilization"]}


def build_evidence_pack(
    candidate: Dict[str, Any],
    timeline: List[Dict[str, Any]],
    scenario_ctx: Dict[str, Any],
    tradeoffs: Optional[Dict[str, Any]] = None,
    comparison: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Numbered facts every agent may cite. Every number comes from the policy
    engine, the cost/impact model or the simulation (with a no-policy run to
    separate the policy's own effect from the background trend); nothing here
    is written by an LLM. Missing information is recorded as an explicit
    'not available' fact so agents can say so instead of guessing.
    """
    from app.climate_knowledge import INDICATOR_REGISTRY as IND
    from app.impact_engine_v2 import affected_indicators
    from app.implementation_planner import (
        NEEDS, PLAYBOOKS, QTY, _blend_shares, _phase_windows, _soft_lower, _value_text, build_quantities, format_inr,
    )
    from app.simulation_v2 import run_simulation

    facts: List[Dict[str, Any]] = []

    def add(kind: str, domains: List[str], text: str, **extra: Any) -> str:
        fid = f"F{len(facts) + 1}"
        facts.append({"id": fid, "kind": kind, "label": KIND_LABEL[kind], "domains": domains, "text": text, **extra})
        return fid

    ALL = ["all"]
    allocations = candidate.get("allocations", [])

    # --- your inputs ---
    city, budget, deadline = scenario_ctx.get("city"), scenario_ctx.get("budget_crore"), scenario_ctx.get("deadline")
    if city:
        add("user_input", ALL, f"City: {city}.")
    else:
        add("unavailable", ALL, "The city was not stated.")
    if budget is not None:
        add("user_input", ["economy", "all"], f"Your budget: {format_inr(budget)}.")
    else:
        add("unavailable", ["economy", "all"], "No budget was set, so affordability cannot be judged against a limit; costs shown are estimates.")
    if deadline:
        add("user_input", ALL, f"Your deadline: {deadline}.")
    else:
        add("unavailable", ALL, "No deadline was set.")

    # --- target: baseline, level, gap, improvement, gap closed ---
    gap = target_gap_info(candidate)
    target = None
    if gap:
        unit_words = _unit_words_safe(gap["unit"])
        nm = _soft_lower(gap["name"])
        add("baseline_data", ALL, f"Starting level (model baseline): {nm} is {_value_text(gap['baseline'], gap['unit'])}.", indicator=gap["indicator"])
        add("user_input", ALL, f"Your target: {scenario_ctx.get('target_text') or nm} (target level {_value_text(gap['target_level'], gap['unit'])}).")
        add("policy_effect", ALL,
            f"Target gap = target level − starting level = {_loose_safe(gap['gap'])} {unit_words}. "
            f"Modelled improvement from this policy at full build-out = {_loose_safe(gap['improvement'])} {unit_words}. "
            f"Share of the target gap closed = improvement ÷ gap = {gap['gap_closed_pct']:.1f}%.",
            indicator=gap["indicator"])
        target = {k: gap[k] for k in ("name", "baseline", "target_level", "gap", "improvement", "gap_closed_pct", "unit")}
    else:
        add("unavailable", ALL, "No usable numeric target was set, so the target gap and the share of it closed cannot be calculated.")

    # --- the policy itself ---
    add("policy_input", ALL, f"Selected policy: {candidate.get('name')}. {candidate.get('description') or ''}".strip())
    feas = candidate.get("feasibility") or {}
    if candidate.get("total_cost_crore") is not None:
        add("policy_input", ["economy", "all"], f"Estimated total cost: {format_inr(candidate['total_cost_crore'])}. Budget status: {feas.get('label', 'not available')}.")
    if tradeoffs:
        risk_data = tradeoffs.get("risks") or {}
        for field, label in (
            ("environmental_side_effects", "Environmental implementation concern"),
            ("social_economic_concerns", "Community or economic implementation concern"),
        ):
            for risk in risk_data.get(field, []) or []:
                add("model_logic", ALL, f"{label}: {risk}")
        difficulty = risk_data.get("implementation_difficulty")
        if difficulty:
            add("model_logic", ALL, f"Implementation capacity check: model assessment is {difficulty}.")
    ranking = candidate.get("ranking") or {}
    if ranking.get("reason"):
        add("policy_input", ALL, f"Ranked #{ranking.get('rank')} of {ranking.get('of')} among the generated policies. {ranking['reason']}")
    diff = _implementation_difficulty(allocations)
    if diff["capacity_utilization"] is not None:
        add("model_logic", ["social", "economy"],
            f"Implementation difficulty is rated {diff['level']}: the policy uses about {diff['capacity_utilization'] * 100:.0f}% "
            "of the model's assumed capacity on average across its actions.")

    timeline_info = candidate.get("timeline") or {}
    start = timeline_info.get("start_year") or (timeline[0]["year"] if timeline else None)
    windows = None
    quantities: List[Dict[str, Any]] = []
    if allocations and start:
        ids = [a["intervention_id"] for a in allocations]
        alloc_by_id = {a["intervention_id"]: a for a in allocations}
        blend = _blend_shares(ids, alloc_by_id)
        windows = _phase_windows(start, timeline_info.get("years_available"), blend["shares"])
        quantities = build_quantities({**candidate, "target_indicator": candidate.get("target_indicator")}, windows)
    for q in quantities:
        add("policy_input", ALL, f"Action: {q['headline']} (estimated cost {q['cost']}).")
        add("model_logic", ALL, f"{q['action']} — {q['role']['label']}. {q['role']['text']}")
        for w in q["warnings"]:
            add("model_logic", ALL, f"{q['action']}: {w}")
    for iid in [a.get("intervention_id") for a in allocations]:
        playbook = PLAYBOOKS.get(iid)
        if not playbook:
            continue
        name = INTERVENTION_REGISTRY.get(iid, {}).get("name", iid)
        for risk, mitigation in playbook.get("risks", []):
            add("planning_assumption", ALL,
                f"Planning risk for {name}: {risk}. Suggested planning response: {mitigation}.",
                intervention_id=iid)
    for iid in [a["intervention_id"] for a in allocations]:
        if iid in NEEDS and iid in QTY:
            add("unavailable", ALL, f"Not available from the current model for {INTERVENTION_REGISTRY[iid]['name'].lower()}: " + "; ".join(NEEDS[iid]) + ".")
    if windows:
        add("policy_input", ALL, f"Indicative implementation windows: plan {windows[0]['start_year']}–{windows[0]['end_year']}, trial {windows[1]['start_year']}–{windows[1]['end_year']}, roll-out {windows[2]['start_year']}–{windows[2]['end_year']}, keep running {windows[3]['start_year']}–{windows[3]['end_year']}.")

    # --- modelled effects of THIS policy at full build-out (isolated from background trends) ---
    effect_rows = ([candidate["primary_impact"]] if candidate.get("primary_impact") else []) + list(candidate.get("co_benefits", []))
    for imp in effect_rows:
        d = IND.get(imp.get("indicator"))
        if not d:
            continue
        add("policy_effect", _agents_for_indicator(imp["indicator"]) or ALL,
            f"{d['name']}: {_value_text(imp['baseline'], imp['unit'])} → {_value_text(imp['projected'], imp['unit'])} "
            f"({_delta_phrase(imp['absolute_change'], imp['unit'], imp['baseline'])}). This is the modelled effect of this policy at full build-out, a planning estimate and not a forecast.",
            indicator=imp["indicator"])
    if gap and not candidate.get("primary_impact"):
        add("policy_effect", ALL, f"This policy has no modelled direct effect on {_soft_lower(gap['name'])}.", indicator=gap["indicator"])

    # --- simulation, with a no-policy run to separate policy effect from background trend ---
    sim_summary: Dict[str, Any] = {}
    if timeline:
        y0, y1, n = timeline[0]["year"], timeline[-1]["year"], len(timeline) - 1
        deadline_index = max(1, min((deadline - y0) if deadline else n, n))
        built_by = y0 + deadline_index
        note = f" Your deadline ({deadline}) is later than the simulation window, so the simulation treats the policy as fully built out by {built_by}." if deadline and deadline > y1 else ""
        add("simulation", ALL, f"Simulation window: {y0}–{y1} ({n} years); the policy phases in gradually and is fully built out by {built_by}.{note}")
        background = run_simulation([], start_year=y0, num_years=n, deadline=deadline)
        affected = set(affected_indicators(allocations))
        key_indicators = list(dict.fromkeys(i for k in AGENT_ORDER for i in AGENTS[k]["indicators"]))
        for ind in key_indicators:
            if ind not in IND or ind not in timeline[0] or ind not in timeline[-1]:
                continue
            s, e, b = timeline[0][ind], timeline[-1][ind], background[-1][ind]
            nm, unit = IND[ind]["name"], IND[ind]["unit"]
            if ind in affected:
                add("simulation", _agents_for_indicator(ind) or ALL,
                    f"{nm} {y0}→{y1}: {_value_text(s, unit)} → {_value_text(e, unit)} with this policy; {_value_text(b, unit)} with no policy. "
                    f"Attributable to the policy within the window: {_delta_phrase(e - b, unit, s)}. "
                    f"Change that happens anyway (background trend): {_delta_phrase(b - s, unit, s)}.",
                    indicator=ind)
            elif abs(e - s) > 1e-9:
                add("background_trend", _agents_for_indicator(ind) or ALL,
                    f"{nm} changes from {_value_text(s, unit)} to {_value_text(e, unit)} over {y0}–{y1} as a background trend. "
                    "This policy has no modelled effect on it, so none of that change is attributable to the policy.",
                    indicator=ind)
        sim_summary = {"start_year": y0, "end_year": y1, "years": n, "fully_built_by": built_by,
                       "deadline": deadline, "horizon_covers_deadline": bool(deadline is None or deadline <= y1)}

    canonical, conflicts = collect_canonical_metrics(candidate, timeline, background if timeline else [], sim_summary)
    for row in canonical:
        add("simulation", _agents_for_indicator(row["indicator"]) or ALL,
            (
                f"{row['name']} canonical values ({row['unit']}): baseline {row['baseline']}; "
                f"full-build-out planning estimate {row['full_buildout'] if row['full_buildout'] is not None else 'not available'}; "
                f"{row.get('sim_end_year') or 'simulation'} with policy {row['policy_sim'] if row['policy_sim'] is not None else 'not available'}; "
                f"no-policy {row['no_policy'] if row['no_policy'] is not None else 'not available'}; "
                f"policy-attributable difference {row['attributable'] if row['attributable'] is not None else 'not available'}."
            ),
            indicator=row["indicator"])
    for conflict in conflicts:
        add("model_logic", _agents_for_indicator(conflict["indicator"]) or ALL, conflict["text"], indicator=conflict["indicator"])
    if sim_summary.get("deadline") and not sim_summary.get("horizon_covers_deadline"):
        add("unavailable", ALL,
            f"The policy deadline ({sim_summary['deadline']}) is after the simulation horizon "
            f"({sim_summary['start_year']}–{sim_summary['end_year']}). Outcomes in {sim_summary['deadline']} "
            "cannot be verified from this simulation and must not be treated as proven.")

    # --- other policies, if a comparison was prepared ---
    if comparison and comparison.get("alternative"):
        alt = comparison["alternative"]
        add("alternative", ALL,
            f"Alternative policy '{alt['name']}' (rank {alt.get('rank')}): cost {alt.get('cost')}; actions {', '.join(alt.get('main_actions') or [])}; "
            f"share of the target gap closed {alt['gap_closed_text']}; implementation difficulty {alt.get('difficulty')}; main trade-off: {alt.get('trade_off')}")
        for row in comparison.get("rows", []):
            add("alternative", ALL, f"Comparison — {row['label']}: this policy {row['selected']}; '{alt['name']}' {row['alternative']}.")

    return {"facts": facts, "target": target, "simulation": sim_summary, "quantities": quantities,
            "canonical_metrics": canonical if timeline else [], "metric_conflicts": conflicts if timeline else []}


def collect_canonical_metrics(
    candidate: Dict[str, Any],
    timeline: List[Dict[str, Any]],
    background: List[Dict[str, Any]],
    sim_summary: Dict[str, Any],
) -> tuple:
    """Baseline / full-build-out / policy-sim / no-policy, plus conflicts between those layers."""
    from app.climate_knowledge import INDICATOR_REGISTRY as IND
    from app.impact_engine_v2 import affected_indicators

    buildout: Dict[str, Dict[str, Any]] = {}
    for imp in ([candidate.get("primary_impact")] if candidate.get("primary_impact") else []) + list(candidate.get("co_benefits") or []):
        if imp and imp.get("indicator"):
            buildout[imp["indicator"]] = imp
    allocations = candidate.get("allocations") or []
    affected = set(affected_indicators(allocations)) if allocations else set()
    keys = list(dict.fromkeys(list(buildout) + [i for k in AGENT_ORDER for i in AGENTS[k]["indicators"]]))
    rows: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []
    y0 = timeline[0]["year"] if timeline else None
    y1 = timeline[-1]["year"] if timeline else None
    for ind in keys:
        d = IND.get(ind)
        if not d:
            continue
        base = timeline[0].get(ind) if timeline else (BASELINE.get(ind) or {}).get("value")
        policy_sim = timeline[-1].get(ind) if timeline else None
        no_policy = background[-1].get(ind) if background else None
        fb = buildout.get(ind)
        full = fb.get("projected") if fb else None
        attributable = None
        if policy_sim is not None and no_policy is not None:
            attributable = round(policy_sim - no_policy, 4)
        row = {
            "indicator": ind, "name": d["name"], "unit": d["unit"],
            "baseline": round(base, 4) if isinstance(base, (int, float)) else base,
            "full_buildout": round(full, 4) if isinstance(full, (int, float)) else full,
            "policy_sim": round(policy_sim, 4) if isinstance(policy_sim, (int, float)) else policy_sim,
            "no_policy": round(no_policy, 4) if isinstance(no_policy, (int, float)) else no_policy,
            "attributable": attributable,
            "sim_start_year": y0, "sim_end_year": y1,
            "affected_by_policy": ind in affected,
        }
        rows.append(row)
        if isinstance(full, (int, float)) and isinstance(policy_sim, (int, float)) and abs(full - policy_sim) > 0.05:
            conflicts.append({
                "indicator": ind,
                "kind": "full_buildout_vs_simulation",
                "full_buildout": full,
                "policy_sim": policy_sim,
                "no_policy": no_policy,
                "text": (
                    f"{d['name']}: the full-build-out planning estimate is {_loose_safe(full)} {d['unit']}, "
                    f"while the {y0}–{y1} simulation projects {_loose_safe(policy_sim)} {d['unit']} with this policy"
                    + (f" and {_loose_safe(no_policy)} {d['unit']} with no policy" if isinstance(no_policy, (int, float)) else "")
                    + ". These are different quantities (isolated full-effect vs time-phased simulation with background trends) "
                    "and must not be treated as interchangeable."
                ),
            })
    return rows, conflicts


def _unit_words_safe(unit: str) -> str:
    from app.implementation_planner import _unit_words
    return _unit_words(unit)


def _loose_safe(value: float) -> str:
    from app.implementation_planner import _loose
    return _loose(value)


def _fact_lines(facts: List[Dict[str, Any]]) -> str:
    return "\n".join(f"[{f['id']}] ({f['label']}) {f['text']}" for f in facts)


# ------------------------------------------------------------
# COORDINATOR
# ------------------------------------------------------------

def classify_question(question: str) -> List[str]:
    low = (question or "").lower()
    return [tag for tag, words in QUESTION_TAGS.items() if any(w in low for w in words)]


def coordinate(
    question: str,
    pack: Dict[str, Any],
    target_indicator: Optional[str],
    candidate: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Select specialists from the selected interventions and their actual modelled effects."""
    tags = classify_question(question)
    why: Dict[str, List[str]] = {k: [] for k in AGENT_ORDER}
    candidate = candidate or {}
    interventions = [a.get("intervention_id") for a in candidate.get("allocations", [])]
    if not interventions:
        interventions = candidate.get("interventions", [])
    for iid in interventions:
        for key in INTERVENTION_EXPERTS.get(iid, ()):
            why[key].append(f"directly relevant to {INTERVENTION_REGISTRY.get(iid, {}).get('name', iid)}")
    # Cost and affordability affect every implementation option.
    why["economy"].append("assesses the selected policy's budget and delivery costs")
    if target_indicator:
        for key in AGENT_ORDER:
            if target_indicator in AGENTS[key]["indicators"]:
                why[key].append("covers the user's target measure")
    touched = {
        f.get("indicator") for f in pack.get("facts", [])
        if f.get("indicator") and (
            f.get("kind") == "policy_effect"
            or (f.get("kind") == "simulation" and "Attributable to the policy within the window" in f.get("text", ""))
        )
    }
    for indicator in touched:
        for key in _agents_for_indicator(indicator):
            why[key].append(f"has a modelled connection to {INDICATOR_REGISTRY.get(indicator, {}).get('name', indicator)}")
    active = [k for k in AGENT_ORDER if why[k]]
    skipped = [k for k in AGENT_ORDER if k not in active]
    return {
        "question_types": tags or ["cross_domain"],
        "adversarial": "adversarial" in tags,
        "selected": [{"key": k, "agent": AGENTS[k]["name"], "icon": AGENTS[k]["icon"], "focus": AGENTS[k]["focus"],
                      "reason": "; ".join(dict.fromkeys(why[k]))} for k in active],
        "skipped": [{"key": k, "agent": AGENTS[k]["name"], "icon": AGENTS[k]["icon"], "reason": "No direct intervention or modelled impact connects this area to the selected policy."} for k in skipped],
    }


# ------------------------------------------------------------
# EVIDENCE VALIDATOR (deterministic)
# ------------------------------------------------------------

_NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> List[str]:
    return [m.replace(",", "") for m in _NUM.findall(text or "")]


def _num_matches(claim_num: str, fact_nums: List[str]) -> bool:
    decimals = len(claim_num.split(".")[1]) if "." in claim_num else 0
    c = float(claim_num)
    tol = 0.5 * 10 ** (-decimals) + 1e-9
    return any(abs(c - float(m)) <= tol for m in fact_nums)


def validate_claim(claim: Dict[str, Any], facts_by_id: Dict[str, Dict[str, Any]], all_numbers: List[str]) -> Dict[str, Any]:
    """
    SUPPORTED / PARTIALLY_SUPPORTED / UNSUPPORTED / UNKNOWN for one claim:
      * every number in the claim must appear in the facts it cites;
      * a claim cannot credit the policy with a change the evidence shows to be
        a background trend, or that was never separated from one;
      * claims stated more strongly than a modelled estimate allows are downgraded.
    """
    text = claim.get("text", "")
    ids = [i for i in claim.get("evidence_ids", []) if i in facts_by_id]
    cited = [facts_by_id[i] for i in ids]
    cited_nums = [n for f in cited for n in _numbers(f["text"])]
    nums = _numbers(text)
    notes: List[str] = []
    ctype = claim.get("type", "fact")
    selected_intervention_ids = {
        str(fact.get("intervention_id"))
        for fact in facts_by_id.values()
        if fact.get("intervention_id")
    }
    selected_actions = [
        fact["text"].split(" (estimated cost", 1)[0].removeprefix("Action: ").strip().lower()
        for fact in facts_by_id.values()
        if fact.get("kind") == "policy_input" and fact.get("text", "").startswith("Action: ")
    ]
    named_interventions = {
        definition["name"].lower()
        for definition in INTERVENTION_REGISTRY.values()
        if definition.get("name")
    }
    selected_actions.extend(
        INTERVENTION_REGISTRY[iid]["name"].lower()
        for iid in selected_intervention_ids
        if iid in INTERVENTION_REGISTRY and INTERVENTION_REGISTRY[iid].get("name")
    )
    mentioned = {action for action in named_interventions if action in text.lower()}
    if mentioned and not any(
        intervention in selected_action
        for intervention in mentioned
        for selected_action in selected_actions
    ):
        return {
            "status": "UNSUPPORTED",
            "notes": ["This claim describes an intervention that is not part of the selected policy."],
            "evidence_ids": ids,
            "explanation": "The intervention does not match the selected policy actions.",
            "metric_values": [],
        }

    if nums:
        unmatched = [n for n in nums if not _num_matches(n, cited_nums)]
        anywhere = [n for n in unmatched if _num_matches(n, all_numbers)]
        if cited and not unmatched:
            status = "SUPPORTED"
        elif len(anywhere) == len(unmatched):
            status = "PARTIALLY_SUPPORTED"
            notes.append("The numbers exist in the data but not in the facts this claim cites." if cited
                         else "The numbers exist in the data, but the claim cites no evidence.")
        else:
            status = "UNSUPPORTED"
            notes.append("A number in this claim does not appear in the model data: "
                         + ", ".join(n for n in unmatched if n not in anywhere) + ".")
    elif cited:
        status = "SUPPORTED" if ctype == "fact" else "PARTIALLY_SUPPORTED"
        if ctype != "fact":
            notes.append("This is reasoning from the cited evidence, not a stated fact.")
    else:
        status = "UNKNOWN"
        notes.append("Stated as an assumption." if ctype == "assumption" else "No evidence was cited for this statement.")

    if status in ("SUPPORTED", "PARTIALLY_SUPPORTED") and ATTRIBUTION.search(text):
        kinds = {f["kind"] for f in cited}
        if "policy_effect" not in kinds and not any("Attributable to the policy" in f["text"] for f in cited) \
                and kinds & {"background_trend", "simulation"}:
            status = "PARTIALLY_SUPPORTED"
            notes.append("Credits the policy with a change, but the cited evidence does not isolate the policy's own contribution.")
        if kinds == {"background_trend"}:
            status = "UNSUPPORTED"
            notes.append("The cited change is a background trend that the policy does not affect.")
    if status == "SUPPORTED" and OVERCLAIM.search(text):
        status = "PARTIALLY_SUPPORTED"
        notes.append("Stated more strongly than a modelled estimate allows.")
    horizon_note = _horizon_overclaim(text, facts_by_id)
    if horizon_note:
        if status == "SUPPORTED":
            status = "UNSUPPORTED"
        elif status == "PARTIALLY_SUPPORTED":
            status = "UNSUPPORTED"
        notes.append(horizon_note)
    return {
        "status": status,
        "notes": notes,
        "evidence_ids": ids,
        "explanation": " ".join(notes) or (
            "Matches the cited model evidence."
            if status == "SUPPORTED"
            else "Interpretation of the cited evidence."
        ),
        "metric_values": [
            {"id": fact["id"], "indicator": fact.get("indicator"), "text": fact["text"]}
            for fact in cited
        ],
    }


def _horizon_overclaim(text: str, facts_by_id: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """A 2035 simulation result is not a verified outcome in a later deadline year."""
    sim_end = None
    deadline = None
    for f in facts_by_id.values():
        m = re.search(r"Simulation window: (\d{4})–(\d{4})", f.get("text") or "")
        if m:
            sim_end = int(m.group(2))
        m2 = re.search(r"Your deadline: (\d{4})", f.get("text") or "")
        if m2:
            deadline = int(m2.group(1))
        m3 = re.search(r"policy deadline \((\d{4})\) is after the simulation horizon \((\d{4})–(\d{4})\)", f.get("text") or "")
        if m3:
            deadline, sim_end = int(m3.group(1)), int(m3.group(3))
    if not sim_end:
        return None
    years = [int(y) for y in re.findall(r"\b(20[2-9]\d)\b", text or "")]
    later = [y for y in years if y > sim_end]
    if not later:
        return None
    if re.search(r"\b(by|in|at|before|reach(?:es|ed)?|achieve[ds]?|proven|verif(?:y|ied)|will be)\b", text or "", re.I):
        return (
            f"The claim refers to {later[0]}, but the simulation only covers through {sim_end}"
            + (f" (deadline {deadline})" if deadline else "")
            + ". Later-year outcomes are not verified by this evidence."
        )
    return None


def validate_all(entries: List[Dict[str, Any]], pack: Dict[str, Any]) -> List[Dict[str, Any]]:
    """entries: [{agent, round, claims:[...]}] -> flat list of validated claims."""
    facts_by_id = {f["id"]: f for f in pack["facts"]}
    all_numbers = [n for f in pack["facts"] for n in _numbers(f["text"])]
    out = []
    for entry in entries:
        for claim in entry.get("claims", []):
            result = validate_claim(claim, facts_by_id, all_numbers)
            out.append({"agent": entry["agent"], "round": entry["round"], "claim": claim.get("text", ""),
                        "type": claim.get("type", "fact"), **result})
    return out


def summarize_validation(validated: List[Dict[str, Any]]) -> Dict[str, int]:
    summary = {"SUPPORTED": 0, "PARTIALLY_SUPPORTED": 0, "UNSUPPORTED": 0, "UNKNOWN": 0}
    for v in validated:
        summary[v["status"]] += 1
    summary["total"] = len(validated)
    return summary


# ------------------------------------------------------------
# POLICY COMPARISON (from real policy data, not keywords)
# ------------------------------------------------------------

_NAME_FILLER = {"plan", "policy", "focused", "strategy", "mix", "only", "your", "requested", "highest", "impact"}


def describe_target(candidate: Dict[str, Any], action: Optional[str]) -> str:
    from app.implementation_planner import _value_text

    indicator, value = candidate.get("target_indicator"), candidate.get("target")
    if not indicator or indicator not in INDICATOR_REGISTRY or value is None:
        return "No numeric target set"
    name, unit = INDICATOR_REGISTRY[indicator]["name"], INDICATOR_REGISTRY[indicator]["unit"]
    verb = (action or "improve").capitalize()
    if candidate.get("target_unit") == "percent":
        return f"{verb} {name} by {value:g}%"
    word = {"below": "to below", "above": "to above", "at_most": "to at most", "at_least": "to at least"}.get(candidate.get("target_direction") or "", "to")
    return f"{verb} {name} {word} {_value_text(value, unit)}"


def policy_metrics(policy_id: Optional[str], name: str, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """The comparable numbers for ONE policy, all read from its stored data."""
    from app.implementation_planner import _soft_lower, format_inr, rate_impact

    gap = target_gap_info(snapshot)
    card, ranking = snapshot.get("card") or {}, snapshot.get("ranking") or {}
    effects: Dict[str, Dict[str, Any]] = {}
    for imp in ([snapshot["primary_impact"]] if snapshot.get("primary_impact") else []) + list(snapshot.get("co_benefits", [])):
        d = INDICATOR_REGISTRY.get(imp.get("indicator"))
        if d:
            effects[imp["indicator"]] = {
                "label": d["name"], "text": _delta_phrase(imp["absolute_change"], imp["unit"], imp["baseline"]),
                "improved": imp.get("direction") == "improved", "pct": abs(imp.get("percentage_change") or 0.0)}
    timeline = snapshot.get("timeline") or {}
    start, deadline = timeline.get("start_year"), timeline.get("deadline_year")
    feasibility = snapshot.get("feasibility") or {}
    return {
        "id": policy_id, "name": name, "rank": ranking.get("rank"), "why_ranked": ranking.get("reason"),
        "cost_crore": snapshot.get("total_cost_crore"),
        "cost": card.get("cost_text") or format_inr(snapshot.get("total_cost_crore")),
        "within_budget": feasibility.get("within_budget"), "budget_status": feasibility.get("label"),
        "main_actions": card.get("main_actions") or [], "impact": card.get("impact_level") or rate_impact(snapshot)["level"],
        "gap_closed_pct": gap["gap_closed_pct"] if gap else None,
        "gap_closed_text": f"{gap['gap_closed_pct']:.1f}%" if gap else "not available (no numeric target)",
        "difficulty": _implementation_difficulty(snapshot.get("allocations", []))["level"],
        "trade_off": card.get("trade_off"), "best_for": card.get("best_for"), "effects": effects,
        "timeline": f"{start}–{deadline}" if start and deadline else "no deadline set",
        "improved_count": sum(1 for e in effects.values() if e["improved"]),
        "primary_gain_pct": (snapshot.get("primary_impact") or {}).get("percentage_change"),
    }


def choose_alternative(
    selected: Dict[str, Any], others: List[Dict[str, Any]], question: str, explicit_id: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Which policy to compare against, and why. In order: the policy the user
    picked; a policy the question names (full name, or a distinctive word that
    only ONE other policy has); otherwise the most relevant one from the actual
    policy metrics (the lowest-cost one if the question is about cost, else the
    one that closes the most of the target gap) — with the reason stated.
    """
    if not others:
        return None
    if explicit_id:
        for o in others:
            if o["id"] == explicit_id:
                return {"policy": o, "how": "chosen_by_you", "why": "You chose this policy to compare against."}
    q = (question or "").lower()
    named = [o for o in others if o["name"].lower() in q]
    if len(named) != 1:
        # A distinctive word of a policy's name counts only if no other policy shares it.
        def words(o: Dict[str, Any]) -> set:
            return {w for w in re.findall(r"[a-z]{5,}", o["name"].lower()) if w not in _NAME_FILLER}

        named = []
        for o in others:
            shared = set().union(*[words(x) for x in others if x is not o]) if len(others) > 1 else set()
            if any(re.search(rf"\b{w}\b", q) for w in words(o) - shared):
                named.append(o)
    if len(named) == 1:
        return {"policy": named[0], "how": "named_in_question", "why": "Your question refers to this policy."}
    pool = [o for o in others if o["within_budget"] is not False] or others
    if "cost" in classify_question(question):
        pick = min(pool, key=lambda o: o["cost_crore"] if o["cost_crore"] is not None else float("inf"))
        why = f"Your question is about cost, so this is the lowest-cost other policy ({pick['cost']})."
    else:
        pick = max(pool, key=lambda o: (o["gap_closed_pct"] or 0.0, o["improved_count"], -(o["cost_crore"] or 0.0)))
        if pick["gap_closed_pct"] is not None:
            why = (f"It closes the largest share of the target gap among the other policies ({pick['gap_closed_text']}); "
                   f"budget status: {(pick['budget_status'] or 'not available').lower()}.")
        else:
            why = "No numeric target was set, so this is the other policy that improves the most areas."
    return {"policy": pick, "how": "best_match", "why": why}


def build_comparison(selected: Dict[str, Any], choice: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Side-by-side comparison table and plain differences, using each policy's own numbers."""
    if not choice:
        return None
    alt = choice["policy"]
    rows = [
        {"label": "Estimated cost", "selected": selected["cost"], "alternative": alt["cost"]},
        {"label": "Share of the target gap closed", "selected": selected["gap_closed_text"], "alternative": alt["gap_closed_text"]},
        {"label": "Main actions", "selected": ", ".join(selected["main_actions"]) or "not available", "alternative": ", ".join(alt["main_actions"]) or "not available"},
    ]
    ids = list(dict.fromkeys(list(selected["effects"]) + list(alt["effects"])))
    for ind in ids:
        a, b = selected["effects"].get(ind), alt["effects"].get(ind)
        rows.append({"label": (a or b)["label"],
                     "selected": a["text"] if a else "no modelled effect", "alternative": b["text"] if b else "no modelled effect"})
    rows += [
        {"label": "Implementation difficulty", "selected": selected["difficulty"], "alternative": alt["difficulty"]},
        {"label": "Timeline", "selected": selected["timeline"], "alternative": alt["timeline"]},
        {"label": "Main trade-off", "selected": selected["trade_off"] or "not available", "alternative": alt["trade_off"] or "not available"},
    ]
    diffs: List[str] = []
    a_name, b_name = selected["name"], alt["name"]
    if selected["cost_crore"] is not None and alt["cost_crore"] is not None and abs(selected["cost_crore"] - alt["cost_crore"]) > 0.5:
        cheaper = selected if selected["cost_crore"] < alt["cost_crore"] else alt
        diffs.append(f"{cheaper['name']} costs less ({selected['cost']} for {a_name} compared with {alt['cost']} for {b_name}).")
    sg, ag = selected["gap_closed_pct"], alt["gap_closed_pct"]
    if sg is not None and ag is not None and abs(sg - ag) > 0.05:
        stronger = selected if sg > ag else alt
        diffs.append(f"For the stated target, {stronger['name']} closes more of the gap ({selected['gap_closed_text']} for {a_name} compared with {alt['gap_closed_text']} for {b_name}).")
    if selected["difficulty"] != alt["difficulty"]:
        diffs.append(f"Implementation difficulty differs: {selected['difficulty']} for {a_name}, {alt['difficulty']} for {b_name}.")
    lead_alt = [e["label"] for k, e in alt["effects"].items() if e["improved"] and e["pct"] > (selected["effects"].get(k, {"pct": 0})["pct"] + 1e-9)]
    lead_sel = [e["label"] for k, e in selected["effects"].items() if e["improved"] and e["pct"] > (alt["effects"].get(k, {"pct": 0})["pct"] + 1e-9)]
    if lead_alt:
        diffs.append(f"{b_name} gives a larger modelled improvement in: {', '.join(lead_alt)}.")
    if lead_sel:
        diffs.append(f"{a_name} gives a larger modelled improvement in: {', '.join(lead_sel)}.")
    if sg is not None and ag is not None and abs(sg - ag) > 0.05:
        better, other = (selected, alt) if sg > ag else (alt, selected)
        diffs.append(f"{better['name']} appears better for the specific goal of reaching your target, while {other['name']} is stronger in other respects only where listed above. Neither should be treated as a guaranteed outcome.")
    return {"matched_named_alternative": choice["how"] != "best_match", "how": choice["how"], "why_selected": choice["why"],
            "note": None if choice["how"] != "best_match" else choice["why"],
            "selected": selected, "alternative": alt, "rows": rows, "differences": diffs}


# ------------------------------------------------------------
# LLM STAGES
# ------------------------------------------------------------

def _llm_json(prompt: str) -> Dict[str, Any]:
    """Generate Debate JSON with the local Ollama model."""
    from app.ollama_client import OllamaError, call_ollama_json, ollama_timeout

    deadline = _DEBATE_DEADLINE.get()
    remaining = 240
    if deadline is not None:
        remaining = min(remaining, deadline - time.monotonic())
    if remaining <= 0:
        raise OllamaError("timeout", "The maximum debate duration was exceeded.")
    output_tokens = 1100 if "Policy Synthesizer" in prompt or "concise policy review summarizer" in prompt else 700
    _DEBATE_PROVIDER.set("ollama")
    return call_ollama_json(
        prompt,
        temperature=0.1,
        num_predict=output_tokens,
        timeout=min(remaining, ollama_timeout()),
        # Agent validation below owns the single retry for invalid structured output.
        max_attempts=1,
    )


def _llm_available() -> bool:
    """Only use Debate Ollama when explicitly enabled and configured."""
    from app.config import settings
    from app.ollama_client import ollama_base_url, ollama_model

    return bool(settings.DEBATE_USE_OLLAMA and ollama_base_url() and ollama_model())


def require_debate_model() -> None:
    """Ensure the local Ollama model is available for Debate."""
    from app.ollama_client import check_ollama

    check_ollama()


COMMON_RULES = """You are {role}, reviewing only this selected policy from this specialty: {focus}

Use only the policy actions and numbered evidence below. Report a concrete failure cause or a specific missing local fact; explain its practical consequence and give a solution that addresses that same cause. Separate grid connection limits from construction or procurement delays. Never invent numbers, local conditions, or policy actions. Mark an unverified local concern as needing verification. Use short, plain sentences and readable terms. {extra}"""

ADVERSARIAL_EXTRA = "- The user asks why NOT to choose this policy: actively look for weaknesses, failure modes and missing evidence. Do not defend the policy."


def _context_block(state: DebateState) -> str:
    p, r = state["selected_policy"], state["requirements"]
    goal = state.get("original_goal") or r.get("target_text") or "not stated"
    return (
        f"USER QUESTION: {state['user_question']}\n\n"
        f"SELECTED POLICY (identity): {p['name']} ({p.get('approach') or 'no approach label'}). {p.get('one_liner') or ''}\n"
        f"ORIGINAL USER GOAL (not the policy): {goal}\n"
        f"Main actions: {', '.join(p.get('main_actions') or []) or 'not available'}\n"
        f"Estimated cost: {p.get('cost_text')} ({p.get('budget_status')}). Timeline: {p.get('timeline_text')}. Expected impact level: {p.get('impact_level') or 'not available'}\n"
        f"USER REQUIREMENTS: city = {r.get('city') or 'not stated'}; target = {r.get('target_text')}; "
        f"budget = {r.get('budget_text')}; deadline = {r.get('deadline') or 'not set'}\n"
    )


def _view_for(pack: Dict[str, Any], agent_key: str) -> List[Dict[str, Any]]:
    return [f for f in pack["facts"] if "all" in f["domains"] or agent_key in f["domains"]]


def compact_evidence_lines(pack: Dict[str, Any], limit: int = 48) -> str:
    """Same compact evidence object for every agent — not the raw timeline."""
    facts = pack.get("facts") or []
    preferred = [f for f in facts if f["kind"] in (
        "user_input", "policy_input", "baseline_data", "policy_effect", "simulation",
        "background_trend", "model_logic", "planning_assumption", "unavailable",
    )]
    chosen = preferred[:limit] if len(preferred) > limit else preferred
    extra = ""
    if len(preferred) > limit:
        extra = f"\n[{len(preferred) - limit} additional facts omitted for context limits; do not invent them.]"
    return _fact_lines(chosen) + extra


def _agent_evidence_lines(state: DebateState, key: str, limit: int = 16) -> str:
    facts = state["simulation_data"].get("facts") or []
    shared = [
        f for f in facts
        if "all" in f.get("domains", [])
        and f.get("kind") in {"user_input", "policy_input", "model_logic", "planning_assumption", "unavailable"}
    ]
    relevant = [
        f for f in facts
        if (
            (key in f.get("domains", []) and f.get("kind") in {
                "baseline_data", "policy_effect", "simulation", "background_trend",
                "model_logic", "unavailable",
            })
            or (f.get("kind") == "policy_effect" and f.get("text", "").startswith("Target gap ="))
        )
    ]
    ordered = list({f["id"]: f for f in shared + relevant}.values())
    chosen = ordered[:limit]
    if len(ordered) > limit:
        chosen.append({
            "id": "OMITTED",
            "label": "context limit",
            "text": f"{len(ordered) - limit} less relevant facts omitted; do not infer their values.",
        })
    return _fact_lines(chosen)


def _claims_schema() -> str:
    return '"claims": [{"text": "one statement you rely on", "evidence_ids": ["F3"], "type": "fact | inference | assumption"}]'


def _round1_prompt(state: DebateState, key: str) -> str:
    a = AGENTS[key]
    extra = ADVERSARIAL_EXTRA if state["coordinator"]["adversarial"] else ""
    extra = (extra + "\n- " if extra else "- ") + a["focus"]
    policy = state["selected_policy"]
    intervention_ids = {
        str(x.get("intervention_id", ""))
        for x in (policy.get("allocations") or []) if isinstance(x, dict)
    }
    checks = {
        "waste_segregation": {
            "waste": "Check household separation, trucks mixing separated loads, contamination, wet-waste processing capacity, and tracking leftover waste.",
            "economy": "Check whether the policy record includes costs for bins, separate routes or vehicles, training, facility capacity, staffing, and ongoing fuel/maintenance.",
            "social": "Check household participation and clear instructions, access for people with mobility or language barriers, and safety or livelihood effects on waste workers.",
        },
        "recycling": {
            "waste": "Check sorting and recycling facility capacity, contamination, equipment operation, recovered-material storage, and whether buyers can take the materials.",
            "economy": "Check facility and equipment costs, operating/maintenance costs, recovered-material revenue assumptions, and whether a buyer or contract is identified.",
            "social": "Check public sorting instructions, convenient drop-off/collection access, and safe, fair roles for formal and informal recycling workers.",
        },
        "solar_expansion": {
            "climate": "GRID CONNECTION ONLY: check feeder hosting capacity and utility connection approvals. Explain how a grid bottleneck could delay connecting completed systems; do not report construction or procurement delays.",
            "economy": "CONSTRUCTION DELIVERY ONLY: the listed solar actions include phased installation, but the policy facts do not give site-readiness dates, equipment delivery dates, or an installer schedule. Report this only as a missing construction schedule, not as a delay already happening. Explain that unscheduled site preparation, deliveries, or crews make build completion hard to plan. Recommend a phased construction schedule covering those dependencies. Do not mention grid capacity, grid approvals, or connection delays.",
            "social": "Check access to benefits, land or rooftop consent, construction impacts, and whether affected residents or workers are identified.",
        },
        "wind_expansion": {
            "climate": "Check whether generation estimates, grid connection, site suitability, and emissions assumptions are available for this selected wind action.",
            "economy": "Check installation, grid connection, maintenance, replacement, and financing costs against the stated budget.",
            "social": "Check community consent, land use, construction impacts, and whether affected residents or workers are identified.",
        },
    }
    relevant_checks = [checks[iid][key] for iid in intervention_ids if iid in checks and key in checks[iid]]
    check_text = "\nSPECIALTY CHECKS FOR THIS POLICY (use only where relevant; these are questions, not claims):\n" + "\n".join(f"- {x}" for x in relevant_checks) if relevant_checks else ""
    return (
        COMMON_RULES.format(role=a["name"], focus=a["focus"], extra=extra) + "\n\n" + _context_block(state)
        + check_text
        + "\nCANONICAL POLICY EVIDENCE FOR YOUR DOMAIN\n"
        + _agent_evidence_lines(state, key)
        + "\n\nReview this policy only from your specialty. Return zero, one, or two distinct findings. Stay silent with an empty issues list when you have no meaningful issue. A finding must name a specific problem for this policy, explain its consequence in plain language, and give a practical step the authority can take. If evidence is missing, state the precise information gap and what should be checked. Use simple natural sentences. Avoid generic concerns, technical jargon, placeholders, and repeated recommendations. Refer only to actions listed under Main actions. Do not state that a risk is already happening unless evidence establishes it. Use model_supported only for direct model evidence, planning_assumption only for a cited planning risk, and needs_verification for an unverified local risk or missing local data. Never invent local facts, costs, staffing, participation, or capacity. Cite only evidence ids that support the finding; unverified issues have no evidence ids or numbers. Do not report an issue that belongs more clearly to another specialist. Return ONLY JSON:\n"
        '{"issues": [{"problem": "A specific policy failure stated as a natural sentence.", "impact": "A plain-language sentence explaining its consequence.", '
        '"suggested_solution": "The authority can take one specific practical action.", "evidence_ids": [], '
        '"evidence_status": "model_supported | planning_assumption | needs_verification"}]}'
    )


def _challenge_prompt(state: DebateState, assessments: List[Dict[str, Any]]) -> str:
    seen = "\n".join(
        f"- {o['agent']} (position: {o.get('position')}): {str(o.get('answer') or '')[:500]}\n"
        f"  Benefits: {'; '.join((o.get('supporting_points') or [])[:3]) or 'none'}\n"
        f"  Harms: {'; '.join((o.get('concerns') or [])[:3]) or 'none'}\n"
        f"  Claims: " + " | ".join(f"{c['text']} {c['evidence_ids']}" for c in (o.get("claims") or [])[:4])
        for o in assessments if o.get("status") == "ok"
    )
    return (
        "You identify cross-domain tensions in a policy impact assessment. Do not invent claims.\n"
        "Each challenge MUST quote or closely paraphrase a real agent claim below and cite evidence ids.\n"
        "Do not write generic agreement. If there is no real tension, return an empty challenges list.\n\n"
        + _context_block(state)
        + "\nEVIDENCE\n" + _agent_evidence_lines(state, "all", 18)
        + "\n\nAGENT ASSESSMENTS\n" + seen
        + "\n\nCROSS-DOMAIN CHALLENGE STAGE. Return ONLY JSON:\n"
        '{"challenges": [{"id": "C1", "topic": "...", "source_agent": "<exact agent name>", '
        '"challenged_agents": ["<exact agent name>"], "claim_quote": "exact or close quote from an assessment", '
        '"tension": "why this is a trade-off, contradiction, or unsupported assumption", '
        '"evidence_ids": ["F1"]}]}'
    )


def _batch_response_prompt(
    state: DebateState,
    challenges: List[Dict[str, Any]],
    responders: List[Dict[str, Any]],
) -> str:
    assessments = {r["agent"]: r for r in state["round_1_arguments"] if r.get("status") == "ok"}
    blocks = []
    for agent in responders:
        original = assessments[agent["agent"]]
        assigned = [
            c for c in challenges
            if agent["agent"] in c.get("challenged_agents", [])
            or agent["agent"] == c.get("source_agent")
        ]
        challenge_lines = "\n".join(
            f"- {c['id']}: {c['source_agent']} challenged {', '.join(c['challenged_agents'])}; "
            f"claim: {c['claim_quote']}; reason: {c['tension']}; evidence: {', '.join(c['evidence_ids'])}"
            for c in assigned
        )
        blocks.append(
            f"AGENT: {agent['agent']} ({AGENTS[agent['agent_key']]['focus']})\n"
            f"ORIGINAL POSITION: {original['position']}. {original['answer']}\n"
            f"CHALLENGES: {challenge_lines}"
        )
    return (
        "BATCHED ROUND 2. For each named agent, independently answer only the real challenge shown. "
        "Do not invent claims, evidence, or disagreements. Decide if the position is defended, revised, or withdrawn. "
        "Keep each response to 1-2 concise sentences and claims to at most 2. "
        "Return one JSON object with a responses array, exactly one item per named agent. "
        "Each item must include agent, challenge_id, response, revised_position, revision_reason, outcome "
        "(defended, revised, or withdrawn), and claims.\n"
        + _context_block(state)
        + "\nRELEVANT EVIDENCE\n"
        + _agent_evidence_lines(state, "all", 18)
        + "\nAGENT RESPONSES\n"
        + "\n\n".join(blocks)
    )


def _text_list(value: Any, limit: int = 6) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("expected a list of strings")
    return [_readable(v.strip()) for v in value if v.strip()][:limit]


def _claims(value: Any) -> List[Dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError("claims must be a list")
    out = []
    for c in value[:8]:
        if not isinstance(c, dict) or not isinstance(c.get("text"), str) or not c["text"].strip():
            raise ValueError("each claim needs text")
        ids = c.get("evidence_ids") or []
        if not isinstance(ids, list):
            raise ValueError("evidence_ids must be a list")
        ctype = c.get("type") if c.get("type") in ("fact", "inference", "assumption") else "fact"
        out.append({"text": _readable(c["text"].strip()), "evidence_ids": [str(i) for i in ids], "type": ctype})
    return out


ISSUE_TOPIC_PATTERNS = {
    "grid_connection": ("grid", "interconnection", "feeder", "network capacity", "connection approval", "connection capacity"),
    "construction_schedule": ("construction", "construction plan", "site preparation", "site prep", "site readiness", "contractor", "installer", "installation schedule", "installation date", "equipment delivery", "delivery date", "procurement schedule", "procurement delay", "build schedule", "construction timeline", "work sequence", "milestone", "schedule"),
    "segregation_participation": ("segregat", "sorting instruction", "sorting guidance", "clear guidance", "accepted materials", "materials each facility accepts", "participation", "outreach", "clear instructions"),
    "waste_quantity_data": ("waste produced per household", "waste production per household", "household waste data", "waste quantity data"),
    "collection_route": ("collection crew", "collection route", "truck", "compartment", "collected load", "separate collection", "transport"),
    "processing_capacity": ("processing capacity", "sorting capacity", "composting capacity", "treatment capacity", "facility capacity"),
    "material_market": ("buyer", "market", "sale price", "recovered material", "material revenue"),
    "project_cost": ("cost", "budget", "financing", "financial", "funding", "funds", "maintenance", "replacement", "operating expense", "operating", "expense", "expenditure", "fuel", "staffing", "vehicle", "equipment", "servicing", "affordability", "price", "payment", "purchase", "spending", "investment", "revenue", "income", "capital"),
    "community_consent": ("community", "landholder", "site consent", "resident consent", "site access", "public access", "permissions", "consult affected"),
    "worker_livelihood": ("waste worker", "worker livelihood", "informal worker", "worker income", "job loss", "local jobs", "employment", "workforce", "wages", "worker safety"),
    "water_supply": ("water supply", "groundwater", "drought", "irrigation", "water availability"),
    "climate_output": ("emissions", "renewable generation", "solar output", "electricity generation", "carbon reduction"),
    "ecology_habitat": ("habitat", "biodiversity", "forest", "wildlife", "ecosystem", "species"),
    "disaster_risk": ("flood", "heat risk", "emergency", "resilience", "disaster"),
}


def _issue_topics(text: str) -> set:
    normalized = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return {
        topic
        for topic, patterns in ISSUE_TOPIC_PATTERNS.items()
        if any(pattern in normalized for pattern in patterns)
    }


GENERIC_ISSUE_TEXT = (
    "specific failure or obstacle", "specific action or local check",
    "large scale deployment may face implementation friction", "implementation friction",
    "generic rollout", "placeholder", "todo", "no specific issue identified",
    "could affect the selected policy", "may face challenges", "improve implementation",
    "not implemented", "planning response for the risk", "not effectively address",
)


class DebateIssuePayload(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    problem: str = Field(min_length=12, max_length=360)
    impact: str = Field(min_length=12, max_length=360)
    suggested_solution: str = Field(min_length=12, max_length=360)
    evidence_ids: List[str] = Field(default_factory=list, max_length=8)
    evidence_status: Literal["model_supported", "planning_assumption", "needs_verification"]

    @field_validator("problem", "impact", "suggested_solution")
    @classmethod
    def reject_generic_or_placeholder_text(cls, value: str) -> str:
        lowered = value.lower()
        if any(term in lowered for term in GENERIC_ISSUE_TEXT):
            raise ValueError("issue contains generic or placeholder wording")
        if len(value.split()) < 5:
            raise ValueError("issue field is too short to explain a concrete finding")
        return value

    @model_validator(mode="after")
    def solution_must_address_problem(self):
        problem_topics = _issue_topics(self.problem)
        solution_topics = _issue_topics(self.suggested_solution)
        if not problem_topics:
            raise ValueError("finding does not name a concrete policy-related cause")
        if problem_topics and not (problem_topics & solution_topics):
            raise ValueError("suggested solution does not address the stated problem")
        return self


class DebateIssuesPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    issues: List[DebateIssuePayload] = Field(max_length=2)


def _parse_round1(raw: Dict[str, Any], valid_evidence_ids: Optional[set] = None) -> Dict[str, Any]:
    response = DebateIssuesPayload.model_validate(raw)
    parsed = []
    for model_item in response.issues:
        item = model_item.model_dump()
        ids = item.get("evidence_ids", [])
        ids = list(dict.fromkeys(str(value) for value in ids))
        basis = item.get("evidence_status")
        if basis == "needs_verification":
            # These are explicitly unverified local risks; discard citations rather than
            # letting an irrelevant or invented id imply support.
            ids = []
        elif valid_evidence_ids is not None and any(eid not in valid_evidence_ids for eid in ids):
            raise ValueError("issue references an unknown evidence id")
        if basis != "needs_verification" and not ids:
            basis = "needs_verification"
        parsed.append({
            "problem": _readable(item["problem"]),
            "impact": _readable(item["impact"]),
            "suggested_solution": _readable(item["suggested_solution"]),
            "evidence_ids": ids,
            "evidence_status": basis,
        })
    # Duplicate entries in a single response invalidate it, so the provider can retry.
    unique = []
    seen = set()
    for issue in parsed:
        key = re.sub(r"[^a-z0-9]+", " ", issue["problem"].lower()).strip()
        if key in seen:
            raise ValueError("response repeats the same issue")
        seen.add(key)
        unique.append(issue)
    return {"issues": unique}


def _parse_challenges(
    raw: Dict[str, Any],
    valid_agents: List[str],
    assessments: List[Dict[str, Any]],
    valid_evidence_ids: Optional[set] = None,
) -> List[Dict[str, Any]]:
    items = raw.get("challenges")
    if not isinstance(items, list):
        raise ValueError("challenges must be a list")
    quotes = " ".join(
        str(a.get("answer") or "") + " " + " ".join(c.get("text") or "" for c in a.get("claims") or [])
        + " " + " ".join(a.get("supporting_points") or []) + " " + " ".join(a.get("concerns") or [])
        for a in assessments if a.get("status") == "ok"
    ).lower()
    out = []
    for i, item in enumerate(items[:8]):
        if not isinstance(item, dict):
            continue
        quote = str(item.get("claim_quote") or "").strip()
        if not quote:
            continue
        source = item.get("source_agent") if item.get("source_agent") in valid_agents else None
        challenged = [n for n in (item.get("challenged_agents") or []) if n in valid_agents]
        evidence_ids = [str(x) for x in (item.get("evidence_ids") or []) if x]
        tokens = [t for t in re.findall(r"[a-z0-9%]{4,}", quote.lower()) if t not in {"this", "that", "with", "from", "policy"}]
        referenced = (not tokens) or any(t in quotes for t in tokens[:6])
        if (
            not source
            or not challenged
            or source in challenged
            or not referenced
            or not evidence_ids
            or (valid_evidence_ids is not None and any(eid not in valid_evidence_ids for eid in evidence_ids))
        ):
            continue
        out.append({
            "id": str(item.get("id") or f"C{i+1}"),
            "topic": _readable(str(item.get("topic") or "").strip()),
            "source_agent": source,
            "challenged_agents": challenged,
            "claim_quote": _readable(quote),
            "tension": _readable(str(item.get("tension") or "").strip()),
            "evidence_ids": evidence_ids,
            "references_real_claim": True,
        })
    return out


def _parse_batched_responses(
    raw: Dict[str, Any],
    challenges: List[Dict[str, Any]],
    responders: List[Dict[str, Any]],
    pack: Dict[str, Any],
) -> List[Dict[str, Any]]:
    items = raw.get("responses")
    if not isinstance(items, list):
        raise ValueError("responses must be a list")
    challenge_by_id = {c["id"]: c for c in challenges}
    responder_by_name = {r["agent"]: r for r in responders}
    parsed: Dict[str, Dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        name, challenge_id = item.get("agent"), item.get("challenge_id")
        if name not in responder_by_name or challenge_id not in challenge_by_id:
            continue
        if name not in (
            challenge_by_id[challenge_id]["challenged_agents"]
            + [challenge_by_id[challenge_id]["source_agent"]]
        ):
            continue
        position = item.get("revised_position")
        response = item.get("response")
        outcome = item.get("outcome")
        if position not in POSITIONS or not isinstance(response, str) or not response.strip():
            continue
        if outcome not in {"defended", "revised", "withdrawn"}:
            continue
        if name in parsed:
            continue
        claims = _claims(item.get("claims", []))
        parsed[name] = {
            "agent_key": responder_by_name[name]["agent_key"],
            "agent": name,
            "icon": responder_by_name[name]["icon"],
            "round": 2,
            "status": "ok",
            "error": None,
            "challenge_to": (
                challenge_by_id[challenge_id]["challenged_agents"][0]
                if name == challenge_by_id[challenge_id]["source_agent"]
                else challenge_by_id[challenge_id]["source_agent"]
            ),
            "challenge": challenge_by_id[challenge_id]["tension"],
            "response": _readable(response.strip()),
            "revised_position": position,
            "revision_reason": _readable(str(item.get("revision_reason") or "").strip()),
            "outcome": outcome,
            "challenge_id": challenge_id,
            "claims": claims,
            "evidence": _evidence_view(claims, pack),
        }
    results = []
    for agent in responders:
        result = parsed.get(agent["agent"])
        if result:
            results.append(result)
        else:
            results.append({
                "agent_key": agent["agent_key"],
                "agent": agent["agent"],
                "icon": agent["icon"],
                "round": 2,
                "status": "unavailable",
                "error": {"category": "malformed_response", "message": "No valid challenge response was returned for this agent."},
            })
    return results


def _parse_round2(raw: Dict[str, Any], valid_targets: List[str]) -> Dict[str, Any]:
    if raw.get("revised_position") not in POSITIONS:
        raise ValueError("revised_position must be one of " + ", ".join(POSITIONS))
    target = raw.get("challenge_to")
    if target is not None and target not in valid_targets:
        target = None
    return {"challenge_to": target, "challenge": _readable(str(raw.get("challenge") or "").strip()),
            "response": _readable(str(raw.get("response") or "").strip()),
            "revised_position": raw["revised_position"], "revision_reason": _readable(str(raw.get("revision_reason") or "").strip()),
            "claims": _claims(raw.get("claims", []))}


def _failure(exc: Exception) -> Dict[str, str]:
    """Safe, classified failure info for the UI; never expose credentials."""
    category = getattr(exc, "category", "malformed_response")
    message = str(exc)
    message = re.sub(r"(?i)(api[_ -]?key|token|authorization)\s*[:=]\s*\S+", r"\1=[redacted]", message)
    result = {"category": category, "message": message[:200] or "The AI reply could not be used."}
    guidance = getattr(exc, "guidance", "")
    if guidance:
        result["guidance"] = guidance[:300]
    return result


def _evidence_view(claims: List[Dict[str, Any]], pack: Dict[str, Any]) -> List[Dict[str, Any]]:
    by_id = {f["id"]: f for f in pack["facts"]}
    ids = list(dict.fromkeys(i for c in claims for i in c["evidence_ids"] if i in by_id))
    return [{"id": i, "kind": by_id[i]["label"], "text": by_id[i]["text"]} for i in ids]


def _validate_agent_issues(issues: List[Dict[str, Any]], pack: Dict[str, Any]) -> List[Dict[str, Any]]:
    facts_by_id = {f["id"]: f for f in pack.get("facts", [])}
    all_numbers = [n for fact in facts_by_id.values() for n in _numbers(fact["text"])]
    validated = []
    for issue in issues:
        evidence_ids = [eid for eid in issue["evidence_ids"] if eid in facts_by_id]
        statement = " ".join((issue["problem"], issue["impact"], issue["suggested_solution"]))
        problem_topics = _issue_topics(issue["problem"])
        cited_topics = _issue_topics(" ".join(facts_by_id[eid]["text"] for eid in evidence_ids))
        if issue["evidence_status"] != "needs_verification" and problem_topics and not (problem_topics & cited_topics):
            raise ValueError("finding cause is not supported by its cited policy evidence")
        evidence_type = "inference" if issue["evidence_status"] != "needs_verification" else "assumption"
        result = validate_claim({"text": statement, "evidence_ids": evidence_ids, "type": evidence_type}, facts_by_id, all_numbers)
        if result["status"] == "UNSUPPORTED":
            notes = "; ".join(result.get("notes", []))
            raise ValueError("finding contains an unsupported fact or number. Remove any number not present in the cited facts and label unverified risks needs_verification. " + notes[:120])
        cited_kinds = {facts_by_id[eid]["kind"] for eid in evidence_ids}
        basis = issue["evidence_status"]
        if "planning_assumption" in cited_kinds:
            basis = "planning_assumption"
        elif not evidence_ids or result["status"] == "UNKNOWN" or "unavailable" in cited_kinds:
            basis = "needs_verification"
        elif basis == "model_supported" and not (cited_kinds & {"policy_effect", "simulation", "model_logic"}):
            basis = "needs_verification"
        elif basis == "model_supported" and any("numbers exist in the data but not in the facts this claim cites" in note.lower() for note in result["notes"]):
            basis = "needs_verification"
        validated.append({
            **issue,
            "evidence_ids": evidence_ids,
            "evidence_status": basis,
            "validation_status": result["status"],
            "evidence": _evidence_view([{"evidence_ids": evidence_ids}], pack),
        })
    return validated


def _run_round1_agent(state: DebateState, key: str) -> Dict[str, Any]:
    a = AGENTS[key]
    base = {"agent_key": key, "agent": a["name"], "icon": a["icon"], "focus": a["focus"], "round": 1}
    evidence_ids = {fact["id"] for fact in state["simulation_data"]["facts"]}
    last_error: Optional[Exception] = None
    prompt = _round1_prompt(state, key)
    retry_reason = ""
    for attempt in range(2):
        try:
            retry = (
                "\n\nRETRY: The previous reply failed content checks (" + retry_reason + "). Fix that problem. Return zero, one, or two complete, distinct findings for this policy and specialty; use an empty issues list if there is no meaningful issue. Refer only to actions under Main actions. Remove placeholders, generic wording, duplicates, and unsupported facts. If local proof is missing, state a precise information gap and what the authority should measure. Do not include unsupported numbers; needs_verification findings have no evidence ids or numbers."
                if attempt else ""
            )
            raw = _llm_json(prompt + retry)
            parsed = _parse_round1(raw, evidence_ids)
            issues = _validate_agent_issues(parsed["issues"], state["simulation_data"])
            return {**base, "status": "ok", "error": None, "issues": issues,
                    "generated_by": _DEBATE_PROVIDER.get()}
        except Exception as exc:
            last_error = exc
            retry_reason = str(exc)[:160] or "the response could not be validated"
            from app.ollama_client import OllamaError
            if isinstance(exc, OllamaError) and exc.category not in {
                "invalid_json", "malformed_response",
            }:
                break
    from app.ollama_client import OllamaError
    if key == "economy" and (
        isinstance(last_error, ValueError)
        or (isinstance(last_error, OllamaError) and last_error.category in {"invalid_json", "malformed_response"})
    ):
        fallback = _deterministic_economy_cost_gap(state)
        if fallback:
            logger.warning(
                "DEBATE %s | Using a deterministic Economy plan check after model validation failed",
                state["debate_id"],
            )
            return {**base, "status": "ok", "error": None, "issues": [fallback],
                    "generated_by": "deterministic"}
    fallback = _deterministic_assessment_fallback(state, key)
    if fallback:
        logger.warning(
            "DEBATE %s | Using a deterministic, evidence-gap assessment for %s after model review failed: %s",
            state["debate_id"], a["name"], str(last_error or "unknown error")[:180],
        )
        return {**base, "status": "ok", "error": None, "issues": [fallback],
                "generated_by": "deterministic"}
    evidence_summary = _deterministic_evidence_summary(state, key)
    if evidence_summary:
        logger.warning(
            "DEBATE %s | Using deterministic model evidence for %s because model review failed: %s",
            state["debate_id"], a["name"], str(last_error or "unknown error")[:180],
        )
        return {**base, "status": "ok", "error": None, "issues": [],
                "assessment_text": evidence_summary, "generated_by": "deterministic"}
    logger.warning("DEBATE %s | Review unavailable for %s after validation retry: %s",
                   state["debate_id"], a["name"], str(last_error or "unknown error")[:180])
    # Keep the reason safe and concise; do not show raw provider responses.
    error = _failure(last_error or ValueError("Assessment could not be generated."))
    if isinstance(last_error, ValueError):
        error["category"] = "validation_failed"
    tries = "after a validation retry" if isinstance(last_error, ValueError) or getattr(last_error, "category", "") == "malformed_response" else ""
    error["message"] = f"Assessment could not be generated {tries} ({error['category']}).".replace("  ", " ").strip()
    return {**base, "status": "unavailable", "error": error,
            "model_data": [f for f in _view_for(state["simulation_data"], key) if f["kind"] != "unavailable"][:6]}


def _deterministic_economy_cost_gap(state: DebateState) -> Optional[Dict[str, Any]]:
    """Return a narrowly grounded cost-gap fallback when the policy has only a total estimate."""
    candidate = state.get("candidate", {})
    policy = state.get("selected_policy", {})
    total_cost = candidate.get("total_cost_crore", candidate.get("cost_crore"))
    if total_cost is None or not policy.get("name"):
        return None

    facts = state.get("simulation_data", {}).get("facts", [])
    detail_pattern = re.compile(
        r"\b(?:operat\w*|maintenan\w*|fuel|staff\w*|replacement)\b.{0,50}"
        r"\b(?:cost\w*|budget\w*|expense\w*|estimate\w*|fund\w*)\b"
        r"|\b(?:cost|budget|expense|estimate|fund\w*)\b.{0,50}"
        r"\b(?:operat\w*|maintenan\w*|fuel|staff\w*|replacement)\b",
        re.IGNORECASE,
    )
    if any(detail_pattern.search(str(fact.get("text", ""))) for fact in facts):
        return None

    policy_name = _readable(str(policy["name"]))
    try:
        issue = DebateIssuePayload.model_validate({
            "problem": f"The {policy_name} total cost estimate does not show annual operating and maintenance expenses for its planned actions.",
            "impact": "Without those recurring costs, the authority cannot tell whether the planned work can continue within its budget.",
            "suggested_solution": "Request an annual operating and maintenance cost breakdown for each planned action before approving the budget.",
            "evidence_ids": [],
            "evidence_status": "needs_verification",
        }).model_dump()
    except (ValueError, TypeError):
        return None
    return {
        **issue,
        "validation_status": "UNKNOWN",
        "evidence": [],
        "generated_by": "deterministic",
    }


def _deterministic_assessment_fallback(state: DebateState, key: str) -> Optional[Dict[str, Any]]:
    """Give the UI a grounded plan-data check when the model review cannot be used."""
    pack = state.get("simulation_data", {})
    facts = pack.get("facts", [])
    allocations = (state.get("selected_policy") or {}).get("allocations") or []
    relevant = [
        fact for fact in facts
        if fact.get("kind") == "unavailable"
        and str(fact.get("text", "")).startswith("Not available from the current model for ")
    ]
    # Prefer a data gap for an intervention this specialist is assigned to review.
    ranked = []
    for fact in relevant:
        match = re.match(r"Not available from the current model for (.+?):", str(fact.get("text", "")))
        action_name = (match.group(1) if match else "").lower()
        for allocation in allocations:
            intervention_id = str(allocation.get("intervention_id", ""))
            specialists = INTERVENTION_EXPERTS.get(intervention_id, ())
            registered_name = str(INTERVENTION_REGISTRY.get(intervention_id, {}).get("name", "")).lower()
            if key in specialists and registered_name == action_name:
                ranked.append((specialists.index(key), fact))
                break
    if not ranked:
        return None
    fact = min(ranked, key=lambda pair: pair[0])[1]
    match = re.match(r"Not available from the current model for (.+?): (.+)\.$", fact["text"])
    if not match:
        return None
    action, missing_inputs = match.groups()
    action = _readable(action)
    issue = {
        "problem": f"The current model lacks {missing_inputs} for the {action} action.",
        "impact": f"Without these local inputs, this assessment cannot estimate how the {action} action will perform in the selected city.",
        "suggested_solution": f"Collect local data on {missing_inputs} for the {action} action and add it to the plan before relying on this estimate.",
        "evidence_ids": [],
        "evidence_status": "needs_verification",
        "validation_status": "UNKNOWN",
        "evidence": [],
        "generated_by": "deterministic",
    }
    return issue


def _deterministic_evidence_summary(state: DebateState, key: str) -> Optional[str]:
    """Summarize existing model facts when a specialist response cannot be validated."""
    facts = _view_for(state.get("simulation_data", {}), key)
    usable = [
        fact for fact in facts
        if fact.get("kind") in {"policy_effect", "simulation", "background_trend", "model_logic"}
        and fact.get("text")
    ]
    if not usable:
        usable = [fact for fact in facts if fact.get("kind") == "policy_input" and fact.get("text")]
    if not usable:
        return None
    details = " ".join(str(fact["text"]).strip() for fact in usable[:3])
    return (
        "The AI review could not be validated, so this is a deterministic summary of the available "
        f"{AGENTS[key]['name'].lower()} evidence: {details}"
    )


def _map_parallel(fn, items: List[Any]) -> List[Any]:
    """Bound concurrent calls to the local Ollama model."""
    cap = MAX_PARALLEL_LLM
    workers = min(cap, max(1, len(items)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(copy_context().run, fn, item)
            for item in items
        ]
        return [future.result() for future in futures]


def _issue_specialty_score(issue: Dict[str, Any], agent_key: str, intervention_ids: set) -> int:
    """Prefer the agent whose remit and the issue's subject match most closely."""
    keywords = {
        "waste": ("waste", "recycl", "segregat", "compost", "collection", "contaminat", "truck", "landfill", "sorting", "material"),
        "climate": ("solar", "grid", "electric", "generation", "renewable", "emission", "carbon", "energy"),
        "ecology": ("habitat", "biodivers", "forest", "wildlife", "ecosystem", "land", "species"),
        "water": ("water", "groundwater", "drought", "irrigation", "runoff"),
        "economy": ("cost", "budget", "price", "buyer", "revenue", "fund", "maintenance", "operating", "finance", "afford"),
        "social": ("resident", "household", "community", "worker", "consent", "access", "participat", "health", "public", "livelihood"),
        "disaster": ("flood", "heat", "emergency", "resilien", "hazard", "disaster"),
    }
    text = " ".join(str(issue.get(field, "")) for field in ("problem", "impact", "suggested_solution")).lower()
    score = sum(5 for word in keywords.get(agent_key, ()) if word in text)
    expert_ranks = [
        experts.index(agent_key)
        for intervention_id in intervention_ids
        if (experts := INTERVENTION_EXPERTS.get(intervention_id)) and agent_key in experts
    ]
    if expert_ranks:
        score += max(0, 4 - min(expert_ranks)) * 2
    return score


def _add_solar_construction_gap(rows: List[Dict[str, Any]], state: DebateState) -> None:
    """Add a clearly labelled plan-data gap when solar delivery dates are absent."""
    intervention_ids = {
        str(item.get("intervention_id", ""))
        for item in (state["selected_policy"].get("allocations") or [])
        if isinstance(item, dict)
    }
    if "solar_expansion" not in intervention_ids:
        return
    economy = next((row for row in rows if row.get("agent_key") == "economy"), None)
    if not economy or economy.get("status") != "ok":
        return
    if any("construction_schedule" in _issue_topics(issue.get("problem", "")) for issue in economy.get("issues", [])):
        return
    facts = " ".join(fact.get("text", "") for fact in state["simulation_data"].get("facts", [])).lower()
    schedule_details = ("equipment delivery schedule", "installer schedule", "site readiness dates", "construction schedule")
    if any(detail in facts for detail in schedule_details):
        return
    finding = {
        "problem": "The solar plan does not give site-readiness, equipment-delivery, or installer dates for construction.",
        "impact": "Without those dates, site preparation, deliveries, and installation crews could fall out of sequence and delay construction.",
        "suggested_solution": "Add a phased construction schedule with site-preparation, equipment-delivery, and installation dates.",
        "evidence_ids": [],
        "evidence_status": "needs_verification",
        "generated_by": "deterministic",
    }
    try:
        finding_model = DebateIssuePayload.model_validate(finding)
        checked = _validate_agent_issues([finding_model.model_dump()], state["simulation_data"])
    except (ValueError, TypeError):
        return
    economy.setdefault("issues", []).extend({**issue, "generated_by": "deterministic"} for issue in checked)


def _issue_tokens(text: str) -> set:
    stopwords = {
        "a", "an", "and", "are", "as", "at", "be", "by", "could", "for", "from", "in", "into",
        "is", "it", "may", "of", "on", "or", "the", "this", "to", "with", "will", "would",
        "their", "they", "them", "that", "which", "what", "when", "where", "while", "than",
        "more", "less", "some", "such", "both", "each", "same", "also", "not", "only", "due",
        "lead", "leading", "result", "resulting", "help", "ensure", "provide", "use", "using",
        "plan", "planned", "policy", "authority", "project", "projects", "implementation",
    }
    tokens = set()
    for token in re.findall(r"[a-z]{4,}", text.lower()):
        if token in stopwords:
            continue
        if token.endswith("ies") and len(token) > 5:
            token = token[:-3] + "y"
        elif token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        tokens.add(token)
    return tokens


def _remove_duplicate_issues(rows: List[Dict[str, Any]], intervention_ids: Optional[set] = None) -> List[Dict[str, Any]]:
    """Drop repeated findings and retain each one under its most relevant specialist."""
    intervention_ids = intervention_ids or set()
    seen: List[Dict[str, Any]] = []
    for row in rows:
        if row.get("status") != "ok":
            continue
        unique = []
        for issue in row.get("issues", []):
            text = re.sub(r"[^a-z0-9]+", " ", issue["problem"].lower()).strip()
            tokens = _issue_tokens(text)
            topics = _issue_topics(issue["problem"])
            evidence_ids = set(issue.get("evidence_ids", []))
            duplicate = next((earlier for earlier in seen if (
                (topics & earlier["topics"] and (
                    bool(evidence_ids & earlier["evidence_ids"])
                    # A shared specific cause plus two shared meaningful terms is
                    # enough even when agents describe its consequences differently.
                    or len(tokens & earlier["tokens"]) >= 2
                ))
                or SequenceMatcher(None, text, earlier["text"]).ratio() >= 0.86
                or (evidence_ids & earlier["evidence_ids"] and tokens and
                    len(tokens & earlier["tokens"]) / max(1, len(tokens | earlier["tokens"])) >= 0.42)
            )), None)
            if duplicate is None:
                unique.append(issue)
                seen.append({
                    "text": text,
                    "tokens": tokens,
                    "topics": topics,
                    "evidence_ids": evidence_ids,
                    "solution_tokens": _issue_tokens(issue["suggested_solution"]),
                    "issue": issue,
                    "row": row,
                })
            elif _issue_specialty_score(issue, row.get("agent_key", ""), intervention_ids) > _issue_specialty_score(
                duplicate["issue"], duplicate["row"].get("agent_key", ""), intervention_ids
            ):
                duplicate["row"]["issues"].remove(duplicate["issue"])
                unique.append(issue)
                duplicate.update({
                    "text": text,
                    "tokens": tokens,
                    "topics": topics,
                    "evidence_ids": evidence_ids,
                    "solution_tokens": _issue_tokens(issue["suggested_solution"]),
                    "issue": issue,
                    "row": row,
                })
        row["issues"] = unique
        if not unique:
            row["duplicate_findings_removed"] = True
    return rows


# ------------------------------------------------------------
# SYNTHESIS
# ------------------------------------------------------------

def _synthesis_issues(state: DebateState, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Return a concise, already de-duplicated set of validated specialist findings."""
    issues = [
        {**issue, "agent": row["agent"], "agent_key": row["agent_key"]}
        for row in state.get("round_1_arguments", []) if row.get("status") == "ok"
        for issue in row.get("issues", [])
    ]
    intervention_ids = {
        str(item.get("intervention_id", ""))
        for item in (state.get("selected_policy", {}).get("allocations") or [])
        if isinstance(item, dict)
    }
    ranked = sorted(
        issues,
        key=lambda issue: _issue_specialty_score(issue, issue["agent_key"], intervention_ids),
        reverse=True,
    )
    return ranked[:limit] if limit is not None else ranked


def _issue_summary(issues: List[Dict[str, Any]], reviews_incomplete: bool = False) -> str:
    if not issues:
        if reviews_incomplete:
            return "No specific issue was reported by completed specialists, and some relevant reviews were unavailable."
        return "No specific implementation issue was identified by the relevant specialists from the available evidence."
    statuses = {issue.get("evidence_status") for issue in issues}
    key_findings = []
    for issue in issues[:3]:
        agent = issue.get("agent") or "Specialist"
        key_findings.append(
            f"{agent}: {issue['problem']} {issue['impact']} Practical step: {issue['suggested_solution']}"
        )
    if len(issues) > len(key_findings):
        key_findings.append(f"{len(issues) - len(key_findings)} additional specialist finding(s) are listed above.")
    limitations = []
    if "planning_assumption" in statuses:
        limitations.append("Planning assumptions need local confirmation.")
    if "needs_verification" in statuses:
        limitations.append("Unverified local risks need checking.")
    if "model_supported" in statuses:
        limitations.append("Model-supported findings use estimates, not verified local outcomes.")
    if reviews_incomplete:
        limitations.append("Some relevant specialist reviews were unavailable, so this summary may be incomplete.")
    summary = " ".join(key_findings)
    if limitations:
        summary += (" " if summary else "") + "Evidence limits: " + " ".join(limitations)
    return summary or "Review the specialist findings above before deciding."


def _fallback_selection_recommendation(candidate: Dict[str, Any], pack: Dict[str, Any]) -> Dict[str, Any]:
    """Cautious, deterministic policy-choice advice based on model evidence."""
    facts = pack.get("facts", [])
    cost_fact = next((f for f in facts if f["text"].startswith("Estimated total cost")), None)
    effect_fact = next((f for f in facts if f.get("kind") == "policy_effect" and "Target gap" not in f["text"]), None)
    gap_fact = next((f for f in facts if f["text"].startswith("Target gap")), None)
    feasibility = candidate.get("feasibility") or {}
    if feasibility.get("within_budget") is False or candidate.get("feasible") is False:
        return {"verdict": "do_not_choose", "reason": {
            "text": "Do not choose this option as proposed because its estimated cost is above the available budget.",
            "evidence_ids": [cost_fact["id"]] if cost_fact else [],
        }}
    if candidate.get("goal_direction_aligned") is False:
        return {"verdict": "do_not_choose", "reason": {
            "text": "Do not choose this option for the stated goal because the modelled effect moves in the opposite direction.",
            "evidence_ids": [effect_fact["id"]] if effect_fact else [],
        }}
    if gap_fact:
        return {"verdict": "choose_with_conditions", "reason": {
            "text": "Consider this option only with local checks and monitoring; its target result is a model estimate, not a verified outcome.",
            "evidence_ids": [gap_fact["id"]] + ([effect_fact["id"]] if effect_fact else []),
        }}
    if feasibility.get("within_budget") is True:
        return {"verdict": "choose_with_conditions", "reason": {
            "text": "It fits the stated budget estimate, but no numeric target was provided to judge goal progress; agree measures and review a pilot before full rollout.",
            "evidence_ids": [cost_fact["id"]] if cost_fact else [],
        }}
    return {"verdict": "insufficient_evidence", "reason": {
        "text": "There is not enough information to recommend choosing this policy; a budget and measurable goal would make the review stronger.",
        "evidence_ids": [],
    }}


def _data_synthesis(state: DebateState) -> Dict[str, Any]:
    """
    Build decision context from evidence and validated specialist issues without
    another model call.
    """
    pack = state["simulation_data"]
    by_kind: Dict[str, List[Dict[str, Any]]] = {}
    for f in pack["facts"]:
        by_kind.setdefault(f["kind"], []).append(f)
    gap = pack.get("target")
    def st(text, ids):
        return {"text": text, "evidence_ids": ids, "type": "fact"}
    gap_fact = next((f for f in pack["facts"] if f["text"].startswith("Target gap")), None)
    cost_fact = next((f for f in pack["facts"] if f["text"].startswith("Estimated total cost")), None)
    tags = state["coordinator"]["question_types"]
    question = state.get("user_question", "").lower()
    parts = []
    if gap_fact and ("target" in tags or "general" in tags or not tags):
        parts.append(st(gap_fact["text"], [gap_fact["id"]]))
    if cost_fact and ("cost" in tags or "general" in tags):
        parts.append(st(cost_fact["text"], [cost_fact["id"]]))
    if not parts:
        parts = [
            st(f["text"], [f["id"]])
            for f in (gap_fact, cost_fact)
            if f
        ] or [{"text": "Not available from the current model.", "evidence_ids": [], "type": "fact"}]
    effects = [f for f in by_kind.get("policy_effect", []) if f.get("indicator") and "Target gap" not in f["text"]]
    if "cost" in tags or "afford" in question or "budget" in question:
        relevant_facts = [f for f in by_kind.get("policy_input", []) if "cost" in f["text"].lower() or "budget" in f["text"].lower()]
    elif "water" in tags or any(word in question for word in ("water", "drought", "groundwater")):
        relevant_facts = [f for f in pack["facts"] if f.get("indicator") in AGENTS["water"]["indicators"]]
    elif "environment" in tags or any(word in question for word in ("forest", "carbon", "emission", "climate", "ecolog")):
        relevant_facts = [f for f in pack["facts"] if f.get("indicator") in AGENTS["climate"]["indicators"] + AGENTS["ecology"]["indicators"]]
    else:
        relevant_facts = effects
    worse = [f for f in relevant_facts if "no change" not in f["text"]]
    caveats = [f for f in pack["facts"] if f["kind"] == "model_logic" and ("only" in f["text"] or "upper limit" in f["text"])]
    agent_issues = _synthesis_issues(state)
    unavailable = [f for f in pack["facts"] if f["kind"] == "unavailable"][:3]
    answer = "unknown" if not gap else ("yes" if gap["gap_closed_pct"] >= 100 else ("partly" if gap["gap_closed_pct"] > 0 else "no"))
    comp = state.get("comparison")
    return {
        "generated_by": "deterministic",
        "direct_answer": {**parts[0], "text": _issue_summary(agent_issues)},
        "supporting_arguments": [st(f["text"], [f["id"]]) for f in worse[:4]],
        "main_concerns": [],
        "implementation_issues": [],
        "strongest_disagreement": {"between": [], "summary": ""},
        "key_tradeoff": st(state["selected_policy"].get("trade_off") or "Not available from the current model.", []),
        "addresses_target": {"answer": answer, "text": (gap_fact["text"] if gap_fact else "No numeric target was set."), "evidence_ids": [gap_fact["id"]] if gap_fact else []},
        "alternative": None,
        "selection_recommendation": _fallback_selection_recommendation(state.get("candidate", {}), pack),
        "recommendation_context": "This deterministic summary is decision support, not a decision.",
        "domain_impacts": {},
        "direct_vs_background": next((f["text"] for f in pack["facts"] if f["kind"] == "simulation" and "Attributable to the policy" in f["text"]), ""),
        "economic_implications": cost_fact["text"] if cost_fact else "Not available from the current model.",
        "social_consequences": "",
        "uncertainties_text": " ".join(f["text"] for f in unavailable),
        "mitigations": [],
        "monitoring_metrics": [],
        "target_evaluable": gap_fact["text"] if gap_fact else "No numeric target was set.",
        "modelled_vs_verified": "All numeric results below are modelled planning estimates, not verified real-world measurements.",
    }


def compute_consensus(round_1: List[Dict[str, Any]], round_2: List[Dict[str, Any]], validated: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    A transparent label, never a made-up percentage. Final position of each
    responding agent = its Round 2 revised position if it gave one, else Round 1.
    """
    final: Dict[str, str] = {}
    for r in round_1:
        if r["status"] == "ok":
            final[r["agent"]] = r["position"]
    for r in round_2:
        if r["status"] == "ok" and r["agent"] in final:
            final[r["agent"]] = r["revised_position"]
    counts = {p: sum(1 for v in final.values() if v == p) for p in POSITIONS}
    n = len(final)
    checked = sum(1 for v in validated if v["status"] != "UNKNOWN")
    supported = sum(1 for v in validated if v["status"] == "SUPPORTED")
    if n < 2:
        label, why = "Not enough agents responded", f"Only {n} agent(s) completed their analysis, so no consensus can be described."
    elif counts["supportive"] / n >= 2 / 3 and counts["concerned"] == 0:
        label = "Mostly supportive"
    elif counts["concerned"] / n >= 2 / 3 and counts["supportive"] == 0:
        label = "Mostly concerned"
    elif counts["supportive"] and counts["concerned"]:
        label = "Divided"
    else:
        label = "Mixed"
    if n >= 2:
        why = (f"{counts['supportive']} supportive, {counts['concerned']} concerned, {counts['mixed']} mixed and {counts['neutral']} neutral "
               f"of {n} agents. {supported} of {len(validated)} checked statements were fully supported by the evidence.")
    return {"label": label, "explanation": why, "counts": counts, "responding_agents": n, "final_positions": final}


# ------------------------------------------------------------
# ORCHESTRATION
# ------------------------------------------------------------

def build_briefing(candidate: Dict[str, Any], scenario_ctx: Dict[str, Any], name: str) -> Dict[str, Any]:
    """The policy summary shown at the top of the Debate page and given to every agent."""
    from app.implementation_planner import format_inr, rate_impact

    card, ranking = candidate.get("card") or {}, candidate.get("ranking") or {}
    timeline = candidate.get("timeline") or {}
    start, deadline = timeline.get("start_year"), timeline.get("deadline_year")
    budget = scenario_ctx.get("budget_crore")
    return {
        "name": name, "approach": card.get("approach"), "one_liner": card.get("one_liner") or candidate.get("description"),
        "cost_text": card.get("cost_text") or format_inr(candidate.get("total_cost_crore")),
        "budget_status": card.get("budget_status") or (candidate.get("feasibility") or {}).get("label"),
        "budget_text": format_inr(budget) if budget is not None else "No budget set",
        "target_text": scenario_ctx.get("target_text") or describe_target(candidate, scenario_ctx.get("action")),
        "timeline_text": f"{start}–{deadline}" if start and deadline else "No deadline set",
        "impact_level": card.get("impact_level") or rate_impact(candidate)["level"],
        "main_actions": card.get("main_actions") or [], "rank": ranking.get("rank"), "trade_off": card.get("trade_off"),
        "city": scenario_ctx.get("city"),
    }


def _compile_debate_graph():
    """Compile the bounded, explicit prepare → assess → challenge → validate → synthesize workflow."""
    from langgraph.graph import END, START, StateGraph

    def prepare(s: DebateGraphState) -> Dict[str, Any]:
        started = time.perf_counter()
        candidate, timeline, ctx = s["candidate"], s["timeline"], s["scenario_ctx"]
        pack = build_evidence_pack(candidate, timeline, ctx, s.get("tradeoffs"), None)
        briefing = build_briefing(candidate, ctx, candidate.get("name") or "Selected policy")
        question = (s.get("question") or "").strip() or DEFAULT_QUESTION
        state: DebateState = {
            "debate_id": s["debate_id"], "user_question": question,
            "selected_policy": {**briefing, "allocations": candidate.get("allocations", [])},
            "original_goal": str(ctx.get("original_goal") or ctx.get("goal") or ctx.get("target_text") or "not stated"),
            "candidate": candidate, "timeline": timeline,
            "requirements": {"city": ctx.get("city"), "target_text": briefing["target_text"],
                             "budget_text": briefing["budget_text"], "deadline": ctx.get("deadline")},
            "simulation_data": pack, "notes": [], "round_1_arguments": [], "round_2_arguments": [],
            "canonical_metrics": pack.get("canonical_metrics", []),
            "metric_conflicts": pack.get("metric_conflicts", []),
            "stage_durations": {},
            "validated_claims": [], "status": "prepared",
        }
        plan = coordinate(question, pack, candidate.get("target_indicator"), candidate)
        state["coordinator"] = plan
        state["selected_agents"] = plan["selected"]
        duration = time.perf_counter() - started
        state["stage_durations"]["prepare"] = round(duration, 3)
        logger.info("DEBATE %s | PREPARED | %.3fs | evidence=%s", s["debate_id"], duration, len(pack["facts"]))
        return {"pack": pack, "briefing": briefing, "state": state, "plan": plan, "question": question}

    def assessments(s: DebateGraphState) -> Dict[str, Any]:
        started = time.perf_counter()
        state, plan = s["state"], s["plan"]
        from app.config import settings
        from app.ollama_client import OllamaError, check_ollama

        llm_ok = _llm_available()
        model_error = None
        if llm_ok:
            try:
                check_ollama()
            except OllamaError as exc:
                model_error = exc
                llm_ok = False
        keys = [a["key"] for a in plan["selected"]]
        if llm_ok:
            _DEBATE_PROVIDER.set("ollama")
            rows = _map_parallel(lambda k: _run_round1_agent(state, k), keys)
            _add_solar_construction_gap(rows, state)
            intervention_ids = {
                str(item.get("intervention_id", ""))
                for item in (state["selected_policy"].get("allocations") or [])
                if isinstance(item, dict)
            }
            rows = _remove_duplicate_issues(rows, intervention_ids)
        else:
            unavailable_error = model_error or OllamaError(
                "not_configured",
                "Configure a local Ollama URL and model to enable Debate.",
            )
            error = _failure(unavailable_error)
            rows = []
            for key in keys:
                fallback = _deterministic_assessment_fallback(state, key)
                if not fallback and key == "economy":
                    fallback = _deterministic_economy_cost_gap(state)
                base = {"agent_key": key, "agent": AGENTS[key]["name"], "icon": AGENTS[key]["icon"],
                        "focus": AGENTS[key]["focus"], "round": 1}
                if fallback:
                    rows.append({**base, "status": "ok", "error": None, "issues": [fallback],
                                 "generated_by": "deterministic"})
                else:
                    evidence_summary = _deterministic_evidence_summary(state, key)
                    if evidence_summary:
                        rows.append({**base, "status": "ok", "error": None, "issues": [],
                                     "assessment_text": evidence_summary, "generated_by": "deterministic"})
                    else:
                        rows.append({**base, "status": "unavailable", "error": error, "issues": []})
            if any(row["status"] == "ok" for row in rows):
                if settings.DEBATE_USE_OLLAMA:
                    state["notes"].append(
                        "Ollama was unavailable; deterministic plan checks and available model evidence were used instead."
                    )
                else:
                    state["notes"].append(
                        "Fast deterministic review mode is active. Enable DEBATE_USE_OLLAMA=true to request slower Ollama specialist reviews."
                    )
            else:
                state["notes"].append(
                    f"Debate AI is unavailable ({error['category']}); the current policy data did not support a deterministic specialist finding."
                )
        duration = time.perf_counter() - started
        state["stage_durations"]["assessments"] = round(duration, 3)
        logger.info(
            "DEBATE %s | INDEPENDENT ASSESSMENTS | %.3fs | %s/%s complete",
            s["debate_id"], duration, sum(r["status"] == "ok" for r in rows),
            len(rows),
        )
        state["round_1_arguments"] = rows
        state["status"] = "assessed"
        return {"state": state, "llm_ok": llm_ok, "round_1": rows}

    def challenge(s: DebateGraphState) -> Dict[str, Any]:
        # Keep the legacy graph node for stored result compatibility; issue review
        # needs no challenge generation and this removes two slow, redundant calls.
        state = s["state"]
        state["round_2_arguments"] = []
        state["challenges"] = []
        state["stage_durations"]["challenges"] = 0.0
        return {"state": state, "round_2": []}

    def validate(s: DebateGraphState) -> Dict[str, Any]:
        started = time.perf_counter()
        state, first, second, pack = s["state"], s["round_1"], s["round_2"], s["pack"]
        checked = []
        for row in first:
            if row.get("status") != "ok":
                continue
            for issue in row.get("issues", []):
                checked.append({
                    "agent": row["agent"], "round": 1,
                    "claim": f"{issue['problem']} {issue['impact']} {issue['suggested_solution']}",
                    "status": issue.get("validation_status", "UNKNOWN"),
                    "notes": [issue.get("evidence_status", "needs_verification")],
                    "evidence_ids": issue.get("evidence_ids", []),
                    "explanation": issue.get("evidence_status", "needs_verification").replace("_", " "),
                    "metric_values": [],
                })
        summary = summarize_validation(checked)
        for agent in {v["agent"] for v in checked}:
            own = [v for v in checked if v["agent"] == agent]
            for row in first + second:
                if row["agent"] == agent and row["status"] == "ok":
                    row["evidence_support"] = {"supported": sum(v["status"] == "SUPPORTED" for v in own), "total": len(own)}
        state["validated_claims"] = checked
        state["status"] = "validated"
        consensus = {"label": "Issue review", "explanation": f"{sum(r['status'] == 'ok' for r in first)} of {len(first)} relevant specialist assessments completed. No agreement is inferred from issue reports.", "counts": {}, "responding_agents": sum(r["status"] == "ok" for r in first), "final_positions": {}}
        duration = time.perf_counter() - started
        state["stage_durations"]["validation"] = round(duration, 3)
        logger.info("DEBATE %s | EVIDENCE VALIDATION | %.3fs | %s claims", s["debate_id"], duration, len(checked))
        return {"state": state, "validated": checked, "summary": summary, "consensus": consensus,
                "round_1": first, "round_2": second}

    def synthesize(s: DebateGraphState) -> Dict[str, Any]:
        started = time.perf_counter()
        state, pack = s["state"], s["pack"]
        synthesis = _data_synthesis(state)
        synthesis["generated_by"] = "deterministic"
        # The final issue list is source material from successful specialists;
        # the summarizer cannot add or rewrite policy risks.
        all_issues = _synthesis_issues(state)
        unavailable_count = sum(row.get("status") != "ok" for row in s["round_1"])
        synthesis["implementation_issues"] = []
        synthesis["main_concerns"] = []
        synthesis["direct_answer"] = {
            "text": _issue_summary(all_issues, reviews_incomplete=bool(unavailable_count)),
            "evidence_ids": [],
            "type": "inference",
        }
        synthesis = _enforce_synthesis_consistency(synthesis, s["candidate"], pack)
        if all_issues and (s["candidate"].get("feasible") is not False
                           and s["candidate"].get("goal_direction_aligned") is not False):
            evidence_ids = list(dict.fromkeys(eid for issue in all_issues for eid in issue["evidence_ids"]))
            synthesis["selection_recommendation"] = {
                "verdict": "choose_with_conditions",
                "reason": {
                    "text": (
                        f"Before proceeding, address this priority finding from {all_issues[0].get('agent', 'the specialists')}: "
                        f"{all_issues[0]['problem']} Practical step: {all_issues[0]['suggested_solution']}"
                    ),
                    "evidence_ids": evidence_ids,
                    "type": "inference",
                },
            }
        if unavailable_count:
            synthesis["selection_recommendation"] = {
                "verdict": "insufficient_evidence",
                "reason": {"text": "Some relevant specialist reviews were unavailable, so there is not enough evidence to recommend this policy yet.",
                           "evidence_ids": [], "type": "inference"},
            }
        if not any(row.get("status") == "ok" for row in s["round_1"]):
            synthesis["direct_answer"] = {
                "text": "No specialist assessment was available; review the policy again before deciding.",
                "evidence_ids": [], "status": "UNKNOWN", "notes": [],
            }
        synthesis, removed = _check_synthesis(synthesis, pack)
        state["final_synthesis"] = synthesis
        state["status"] = "complete"
        duration = time.perf_counter() - started
        state["stage_durations"]["synthesis"] = round(duration, 3)
        logger.info(
            "DEBATE %s | FINAL SYNTHESIS | %.3fs | %s",
            s["debate_id"], duration, synthesis.get("generated_by"),
        )
        result = {
            "debate_id": s["debate_id"], "question": s["question"], "policy": s["briefing"],
            "requirements": state["requirements"], "coordinator": s["plan"],
            "agents": [{**a, "status": next((r["status"] for r in s["round_1"] if r["agent_key"] == a["key"]), "unavailable")} for a in s["plan"]["selected"]],
            "round_1": s["round_1"], "round_2": s["round_2"],
            "challenges": state.get("challenges", []),
            "evidence_validation": {"claims": s["validated"], "summary": s["summary"], "removed_from_final": removed},
            "synthesis": synthesis, "consensus": s["consensus"],
            "evidence": {"facts": [{"id": f["id"], "kind": f["label"], "text": f["text"]} for f in pack["facts"]],
                         "simulation": pack["simulation"], "target": pack["target"]},
            "notes": state["notes"],
            "synthesis_error": state.get("synthesis_error"),
            "stage_durations": state["stage_durations"],
            "ai": {"available": s["llm_ok"], "agents_selected": len(s["plan"]["selected"]),
                   "agents_responded": sum(r["status"] == "ok" for r in s["round_1"]),
                   "agents_unavailable": sum(r["status"] != "ok" for r in s["round_1"])},
        }
        return {"state": state, "synthesis": synthesis, "removed": removed, "result": result}

    graph = StateGraph(DebateGraphState)
    graph.add_node("prepare", prepare)
    graph.add_node("independent_assessments", assessments)
    graph.add_node("cross_domain_challenge", challenge)
    graph.add_node("evidence_validation", validate)
    graph.add_node("final_synthesis", synthesize)
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "independent_assessments")
    graph.add_edge("independent_assessments", "cross_domain_challenge")
    graph.add_edge("cross_domain_challenge", "evidence_validation")
    graph.add_edge("evidence_validation", "final_synthesis")
    graph.add_edge("final_synthesis", END)
    return graph.compile()


_DEBATE_GRAPH = None


def run_debate(
    candidate: Dict[str, Any],
    timeline: List[Dict[str, Any]],
    question: Optional[str],
    scenario_ctx: Dict[str, Any],
    tradeoffs: Optional[Dict[str, Any]] = None,
    comparison: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Run one bounded LangGraph workflow for exactly one selected policy.
    """
    debate_id = uuid.uuid4().hex[:8]
    started = time.perf_counter()
    logger.info("DEBATE %s | STARTED | policy=%r", debate_id, candidate.get("name"))
    global _DEBATE_GRAPH
    if _DEBATE_GRAPH is None:
        _DEBATE_GRAPH = _compile_debate_graph()
    if comparison:
        logger.warning("DEBATE %s | Ignoring deprecated comparison input; debate is scoped to the selected policy", debate_id)
    deadline = started + 240
    token = _DEBATE_DEADLINE.set(deadline)
    try:
        output = _DEBATE_GRAPH.invoke({
            "debate_id": debate_id,
            "candidate": candidate,
            "timeline": timeline,
            "question": question or DEFAULT_QUESTION,
            "scenario_ctx": scenario_ctx,
            "tradeoffs": tradeoffs,
        })
    finally:
        _DEBATE_DEADLINE.reset(token)
    result = output["result"]
    result["stage_durations"]["total"] = round(time.perf_counter() - started, 3)
    result["duration_seconds"] = result["stage_durations"]["total"]
    logger.info(
        "DEBATE %s | COMPLETE | %.3fs | agents=%s/%s | synthesis=%s",
        debate_id, result["duration_seconds"], result["ai"]["agents_responded"],
        result["ai"]["agents_selected"],
        result["synthesis"]["generated_by"],
    )
    return result


def _check_synthesis(synthesis: Dict[str, Any], pack: Dict[str, Any]) -> tuple:
    """Validate every statement in the synthesis; drop unsupported ones instead of presenting them as fact."""
    facts_by_id = {f["id"]: f for f in pack["facts"]}
    all_numbers = [n for f in pack["facts"] for n in _numbers(f["text"])]
    removed: List[Dict[str, str]] = []
    fallback = "This review uses the available policy information."

    def check(st: Optional[Dict[str, Any]], where: str) -> Optional[Dict[str, Any]]:
        if not st or not st.get("text"):
            return st
        res = validate_claim({"text": st["text"], "evidence_ids": st.get("evidence_ids", []), "type": st.get("type", "fact")}, facts_by_id, all_numbers)
        st = {**st, "status": res["status"], "notes": res["notes"], "evidence_ids": res["evidence_ids"]}
        if res["status"] == "UNSUPPORTED":
            removed.append({"where": where, "text": st["text"], "reason": "; ".join(res["notes"])})
            return None
        return st

    out = dict(synthesis)
    checked_direct = check(synthesis["direct_answer"], "direct answer")
    if checked_direct is None:
        summary_parts = []
        summary_ids = []
        target_gap = next((f for f in pack.get("facts", []) if f["text"].startswith("Target gap =")), None)
        cost = next((f for f in pack.get("facts", []) if f["text"].startswith("Estimated total cost:")), None)
        if target_gap:
            summary_parts.append(target_gap["text"])
            summary_ids.append(target_gap["id"])
        else:
            summary_parts.append("No numeric target was provided, so target achievement cannot be assessed.")
            missing_target = next((f for f in pack.get("facts", []) if "No usable numeric target was set" in f["text"]), None)
            if missing_target:
                summary_ids.append(missing_target["id"])
        if cost:
            summary_parts.append(cost["text"])
            summary_ids.append(cost["id"])
        checked_direct = {
            "text": " ".join(summary_parts) if summary_parts else fallback,
            "evidence_ids": summary_ids,
            "status": "SUPPORTED" if summary_ids else "UNKNOWN",
            "notes": [],
        }
    out["direct_answer"] = checked_direct
    out["key_tradeoff"] = check(synthesis["key_tradeoff"], "key trade-off") or {"text": fallback, "evidence_ids": [], "status": "UNKNOWN", "notes": []}
    out["supporting_arguments"] = [s for s in (check(x, "supporting argument") for x in synthesis["supporting_arguments"]) if s]
    out["main_concerns"] = [s for s in (check(x, "concern") for x in synthesis["main_concerns"]) if s]
    out["implementation_issues"] = [
        s for s in (check(x, "implementation issue") for x in synthesis.get("implementation_issues", [])) if s
    ]
    ta = synthesis["addresses_target"]
    checked_ta = check({"text": ta.get("text", ""), "evidence_ids": ta.get("evidence_ids", []), "type": "fact"}, "target statement") if ta.get("text") else None
    out["addresses_target"] = {"answer": ta["answer"], "text": checked_ta["text"] if checked_ta else "", "evidence_ids": checked_ta["evidence_ids"] if checked_ta else [],
                               "status": checked_ta["status"] if checked_ta else "UNKNOWN"}
    choice = synthesis.get("selection_recommendation")
    if choice:
        reason = choice.get("reason") or {}
        checked_reason = check(reason, "policy choice") if isinstance(reason, dict) else None
        out["selection_recommendation"] = {
            "verdict": choice["verdict"] if checked_reason and checked_reason.get("status") in ("SUPPORTED", "PARTIALLY_SUPPORTED") else "insufficient_evidence",
            "reason": checked_reason or {"text": "The available evidence does not support a recommendation.", "evidence_ids": [], "status": "UNKNOWN", "notes": []},
        }
    else:
        out["selection_recommendation"] = None
    alt = synthesis.get("alternative")
    if alt:
        checked_alt = check({"text": alt["text"], "evidence_ids": alt.get("evidence_ids", []), "type": "inference"}, "alternative")
        out["alternative"] = {"name": alt["name"], "text": checked_alt["text"], "status": checked_alt["status"]} if checked_alt else None
    return out, removed


def _enforce_synthesis_consistency(
    synthesis: Dict[str, Any], candidate: Dict[str, Any], pack: Dict[str, Any]
) -> Dict[str, Any]:
    """Keep the recommendation and target statement consistent with known inputs."""
    out = dict(synthesis)
    if not pack.get("target"):
        out["addresses_target"] = {
            "answer": "unknown",
            "text": "No numeric target was provided, so target achievement cannot be assessed.",
            "evidence_ids": [],
        }
    feasibility = candidate.get("feasibility") or {}
    choice = out.get("selection_recommendation")
    if choice and (feasibility.get("within_budget") is False or candidate.get("feasible") is False):
        out["selection_recommendation"] = _fallback_selection_recommendation(candidate, pack)
    elif choice and not pack.get("target") and feasibility.get("within_budget") is True and choice.get("verdict") == "do_not_choose":
        out["selection_recommendation"] = _fallback_selection_recommendation(candidate, pack)
    elif choice and feasibility.get("within_budget") is True and choice.get("verdict") == "do_not_choose":
        reason = str((choice.get("reason") or {}).get("text", "")).lower()
        if any(term in reason for term in ("over budget", "unaffordable", "exceeds the budget", "above the available budget")):
            out["selection_recommendation"] = _fallback_selection_recommendation(candidate, pack)
    if candidate.get("goal_direction_aligned") is False:
        out["selection_recommendation"] = _fallback_selection_recommendation(candidate, pack)
    return out


def to_persistable(result: Dict[str, Any]) -> Dict[str, Any]:
    """
    Maps a debate result onto the shape persistence_v2.persist_agent_debate
    already stores in AgentOutput / Debate / DebateMessage — no schema change.
    The 'confidence' columns hold the share of the agent's checked statements
    that the evidence fully supported (0-1), never a made-up number.
    """
    def ratio(r: Dict[str, Any]) -> float:
        e = r.get("evidence_support") or {}
        return round(e["supported"] / e["total"], 2) if e.get("total") else 0.0

    outputs, messages = [], []
    for r in result["round_1"]:
        issues = r.get("issues", [])
        if r["status"] == "ok" and not issues:
            continue
        text = (
            " ".join(f"{i['problem']} {i['impact']} {i['suggested_solution']}"
                      for i in issues)
            or "Assessment unavailable; no finding was produced."
        ) if r["status"] == "ok" else f"{r['agent']} assessment unavailable ({r['error']['category']})."
        outputs.append({"agent": r["agent"], "recommendation": text,
                        "metrics": {"issue_count": len(issues), "evidence_statuses": [i.get("evidence_status") for i in issues]},
                        "risks": [i["problem"] for i in issues], "confidence": ratio(r)})
        messages.append({"agent_name": r["agent"], "message": f"Round 1 — {text}", "confidence": ratio(r)})
    for r in result["round_2"]:
        text = (f"Challenge to {r['challenge_to'] or 'the group'}: {r['challenge']} Response: {r['response']}" if r["status"] == "ok"
                else f"{r['agent']} could not complete Round 2.")
        messages.append({"agent_name": r["agent"], "message": f"Round 2 — {text}", "confidence": ratio(r)})
    syn = result["synthesis"]
    messages.append({"agent_name": "Policy Synthesizer", "message": syn["direct_answer"]["text"], "confidence": 0.0})
    for i, m in enumerate(messages):
        m["sequence"] = i
    return {
        "topic": result["question"], "agent_outputs": outputs, "messages": messages,
        "synthesis": {"recommendation": syn["direct_answer"]["text"], "reasoning": syn["key_tradeoff"]["text"],
                      "trade_offs": [syn["key_tradeoff"]["text"]], "risks": [c["text"] for c in syn["main_concerns"]], "confidence": 0.0},
    }
