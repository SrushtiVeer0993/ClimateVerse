"""
Policy Engine v2 — dynamic, registry-based candidate policy generation.

This is the Phase 5 (+ Phase 6 cost model) refactor: it turns a
validated `structured_requirement` (see
app/copilot.py:build_structured_requirement, or spec section 9) into a
small, diverse set of CANDIDATE policies built by combining reusable
Interventions from the climate-knowledge registry — never a fixed
catalogue of pre-defined policy templates, and never an abstract
0-100 "intensity" (see the OLD app/policy_engine.py for that
still-in-use legacy approach, kept for backward compatibility until
the frontend/Scenario flow is migrated to this module in a later
phase).

Pipeline implemented here:

    structured_requirement
        -> validate_requirement()          (domain/indicator/intervention checks)
        -> generate_candidate_policies()    (diverse strategies)
              -> determine_feasible_quantity()   (BUDGET -> COST MODEL -> QUANTITY)
              -> calculate_policy_cost()
              -> project_indicator_changes()     (lightweight impact projection)
              -> evaluate_target_status()        (baseline vs projected vs target)
              -> validate_policy()
              -> evaluate_policy()               (exposed dimensions, no hidden score)

SCOPE NOTE: `project_indicator_changes` is a deliberately simple,
LINEAR, single-step projection (coefficient x quantity added straight
to the baseline) — not a year-by-year simulation. It exists so
candidate policies can be compared and target achievement estimated
now. It will be superseded by the modular year-by-year Simulation
Engine + generalized Impact Engine (later phases) without changing
this module's public output shape (the same baseline/projected/
target_status fields the spec's Impact Engine section defines) — only
how those numbers get computed will change.
"""
import math
from datetime import date
from itertools import combinations
from typing import Any, Dict, List, Optional

from app.implementation_planner import (
    PLAIN, _change_text, build_risks, format_inr, rate_impact, target_progress,
)
from app.climate_knowledge import (
    normalize_target_direction,
    target_unit_compatible,
    CLIMATE_DOMAINS,
    is_valid_domain,
    INDICATOR_REGISTRY,
    INTERVENTION_REGISTRY,
    interventions_for_domain,
    interventions_for_indicator,
    BASELINE,
)

# No budget specified for an intervention -> fall back to this share
# of its max feasible capacity so a policy can still be generated and
# compared. This is a placeholder assumption, not a real constraint —
# surfaced to the caller via each allocation's "assumption" field.
DEFAULT_DEPLOYMENT_SHARE = 0.3

DEFAULT_NUM_CANDIDATES = 8

# Feasibility is judged on UNROUNDED numbers. Quantities are floored (never
# rounded up) to 2 decimals, so a policy's cost can never exceed the budget
# it was allocated. This epsilon only absorbs binary floating-point noise
# (1e-9 crore = 0.01 rupee) — it is NOT a business tolerance, and a cost
# that is visibly above the budget can never pass.
FEASIBILITY_EPSILON_CRORE = 1e-9


def _floor_to(value: float, places: int = 2) -> float:
    factor = 10 ** places
    return math.floor(value * factor) / factor


def _outcome_signature(policy: Dict[str, Any]) -> tuple:
    """Cost + every modelled indicator outcome, rounded — equal signatures = same policy in effect."""
    impacts = []
    if policy.get("primary_impact"):
        impacts.append(policy["primary_impact"])
    impacts.extend(policy.get("co_benefits", []))
    return (
        round(policy["total_cost_crore"], 1),
        tuple(sorted((i["indicator"], round(i["projected"], 2)) for i in impacts)),
    )


# ============================================================
# VALIDATION  (Phase 10, scoped to what the Policy Engine needs)
# ============================================================

def validate_requirement(requirement: Dict[str, Any]) -> Dict[str, Any]:
    """
    Checks the requirement is buildable at all: valid domain, and at
    least one supported intervention available.

    The candidate pool is domain-native interventions UNION
    interventions that affect the target indicator (some indicators,
    e.g. co2_mt, are cross-cutting — their own domain has no
    interventions of its own, but interventions from other domains
    still move them as a secondary/co-benefit effect; see
    interventions_for_indicator). Requested interventions are trusted
    as-is (Copilot already validates them against the full registry
    before they get here) rather than re-filtered to this pool — a
    user-named intervention from a different-but-relevant domain is
    not "unsupported".

    Returns {"ok": True, "pool": [...]} or
            {"ok": False, "reason": "..."} — never silently substitutes
    an unrelated domain/intervention (spec section 10).
    """
    domain = requirement.get("domain")

    if not domain or not is_valid_domain(domain):
        return {
            "ok": False,
            "reason": (
                "No supported climate domain could be identified for "
                "this request."
            ),
        }

    indicator = (requirement.get("goal") or {}).get("indicator")

    domain_pool = interventions_for_domain(domain)
    indicator_pool = interventions_for_indicator(indicator) if indicator else []
    combined_pool = list(dict.fromkeys(domain_pool + indicator_pool))

    requested = [
        i for i in (requirement.get("requested_interventions") or [])
        if i in INTERVENTION_REGISTRY
    ]
    unsupported_requests = requirement.get("unsupported_requests") or []

    # The user named specific interventions, but NONE of them resolved
    # to anything ClimateVerse models — do not silently fall back to
    # the domain's full intervention set as if nothing was asked for
    # (spec section 10 / test 6). Only trip this when the user asked
    # for something specific; an empty request is not an error.
    if not requested and unsupported_requests:
        return {
            "ok": False,
            "reason": (
                "This intervention is not currently modeled by "
                f"ClimateVerse: {', '.join(unsupported_requests)}."
            ),
        }

    # The user's named interventions come first (they drive the
    # "User-Requested Mix" strategy), followed by the rest of the
    # relevant pool so the other strategies can still offer genuinely
    # different alternatives rather than collapsing to just the
    # requested set.
    pool = list(dict.fromkeys(requested + combined_pool))

    if not pool:
        return {
            "ok": False,
            "reason": f"No interventions are currently modeled for '{domain}'.",
        }

    return {"ok": True, "pool": pool}


# ============================================================
# COST MODEL  (Phase 6)
# ============================================================

def determine_feasible_quantity(
    intervention_id: str,
    allocated_budget_crore: Optional[float],
) -> Dict[str, Any]:
    """
    USER BUDGET -> COST MODEL -> MAXIMUM FEASIBLE IMPLEMENTATION QUANTITY.

    Never turns budget directly into intensity — always divides by the
    intervention's documented cost-per-unit, then caps at the
    intervention's max real-world deployment quantity.
    """
    definition = INTERVENTION_REGISTRY[intervention_id]
    cost_per_unit = definition["cost_per_unit_crore"]
    max_quantity = definition["max_quantity"]

    if allocated_budget_crore is None:
        quantity = _floor_to(max_quantity * DEFAULT_DEPLOYMENT_SHARE)
        return {
            "intervention_id": intervention_id,
            "name": definition["name"],
            "quantity": quantity,
            "unit": definition["implementation_unit"],
            "cost_crore": quantity * cost_per_unit,
            "capped_by_max_capacity": False,
            "assumption": (
                "No budget specified — used a default "
                f"{int(DEFAULT_DEPLOYMENT_SHARE * 100)}% of max feasible "
                "capacity as a placeholder deployment level."
            ),
        }

    raw_quantity = (
        allocated_budget_crore / cost_per_unit if cost_per_unit > 0 else 0.0
    )
    quantity = max(0.0, min(raw_quantity, max_quantity))
    capped = raw_quantity > max_quantity

    # Floor, never round up: cost = quantity x unit cost <= allocated budget.
    quantity = _floor_to(quantity)

    return {
        "intervention_id": intervention_id,
        "name": definition["name"],
        "quantity": quantity,
        "unit": definition["implementation_unit"],
        "cost_crore": quantity * cost_per_unit,
        "capped_by_max_capacity": capped,
        "assumption": (
            "Allocated budget exceeds what this intervention can "
            "physically absorb — capped at its max feasible capacity."
            if capped
            else None
        ),
    }


def calculate_policy_cost(allocations: List[Dict[str, Any]]) -> float:
    """Exact (unrounded) total. Round only when presenting."""
    return math.fsum(a["cost_crore"] for a in allocations)


# ============================================================
# IMPACT PROJECTION  (lightweight stand-in for the Phase 7/8
# Simulation + Impact Engines — see module docstring)
# ============================================================

def project_indicator_changes(
    allocations: List[Dict[str, Any]], baseline_overrides: Optional[Dict[str, float]] = None
) -> Dict[str, Dict[str, Any]]:
    deltas: Dict[str, float] = {}

    for alloc in allocations:
        definition = INTERVENTION_REGISTRY[alloc["intervention_id"]]
        quantity = alloc["quantity"]
        for impact in definition["impacts"]:
            sign = 1.0 if impact["effect_type"] == "increases" else -1.0
            deltas[impact["indicator"]] = (
                deltas.get(impact["indicator"], 0.0)
                + sign * impact["coefficient"] * quantity
            )

    results: Dict[str, Dict[str, Any]] = {}

    for indicator_id, delta in deltas.items():
        base = BASELINE.get(indicator_id)
        indicator_def = INDICATOR_REGISTRY.get(indicator_id)
        baseline_value = (baseline_overrides or {}).get(indicator_id)
        if baseline_value is None and base:
            baseline_value = base["value"]
        if baseline_value is None or not indicator_def:
            continue
        projected_value = baseline_value + delta

        if indicator_def["unit"] == "%" or indicator_def["unit"].startswith("index (0-100"):
            # percent and 0-100 index scales cannot leave their range
            projected_value = max(0.0, min(100.0, projected_value))
        else:
            projected_value = max(0.0, projected_value)

        absolute_change = projected_value - baseline_value
        percentage_change = (
            round(absolute_change / baseline_value * 100.0, 2)
            if baseline_value
            else None
        )

        lower_is_better = indicator_def["direction"] == "lower_is_better"
        if absolute_change == 0:
            direction = "unchanged"
        elif (absolute_change < 0) == lower_is_better:
            direction = "improved"
        else:
            direction = "worsened"

        results[indicator_id] = {
            "indicator": indicator_id,
            "unit": indicator_def["unit"],
            "baseline": round(baseline_value, 4),
            "projected": round(projected_value, 4),
            "absolute_change": round(absolute_change, 4),
            "percentage_change": percentage_change,
            "direction": direction,
        }

    return results


def estimate_required_budget(
    current_budget: Optional[float],
    target_value: Optional[float],  # the magnitude of change that is needed
    achieved_magnitude: float,
) -> Optional[float]:
    """
    Spec section 28: "If budget is insufficient: show required budget
    if it can be calculated." A linear scaling ESTIMATE only (this
    model's cost-per-unit and coefficients are both linear, so doubling
    spend roughly doubles achieved progress) — clearly a rough figure,
    not a guarantee. Returns None (cannot be calculated) when there's
    no budget to scale from or zero progress was achieved (can't
    extrapolate a rate from zero).
    """
    if not current_budget or not achieved_magnitude or achieved_magnitude <= 0 or not target_value:
        return None
    return round(current_budget * (target_value / achieved_magnitude), 2)


def compare_to_target(
    impact: Dict[str, Any],
    target_value: Optional[float],
    target_unit: Optional[str],
    target_direction: Optional[str] = None,
    target_unit_label: Optional[str] = None,
    current_budget: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    THE one place a projection is compared with a target (also used by
    app/impact_engine_v2.py). A target is never confused across types:

      percent  -> relative change from baseline (decrease|increase): "reduce CO2 by 30%"
      absolute -> a LEVEL the indicator must end at (below|above strict,
                  at_most|at_least inclusive): "AQI below 40"

    A target whose unit cannot be measured by the indicator (e.g. "1000 MW"
    vs a % indicator) is reported as `target_unit_incompatible` instead of
    being compared. Never claims guaranteed achievement.
    """
    if target_value is None or impact is None:
        return None

    indicator_id = impact["indicator"]
    unit = target_unit if target_unit in ("percent", "absolute") else "percent"
    direction = normalize_target_direction(target_direction, unit, indicator_id)
    wants_down = direction in ("decrease", "below", "at_most")

    base = {
        **impact,
        "target": target_value,
        "target_unit": unit,
        "target_direction": direction,
        "target_unit_label": target_unit_label,
        "required_budget_estimate_crore": None,
    }

    if unit == "absolute" and not target_unit_compatible(indicator_id, target_unit_label):
        return {
            **base,
            "target_gap": None,
            "target_status": "target_unit_incompatible",
            "comparison": (
                f"Target unit '{target_unit_label}' cannot be compared with "
                f"{INDICATOR_REGISTRY[indicator_id]['name']} ({impact.get('unit')})."
            ),
        }

    absolute_change = impact["absolute_change"]
    moved_correct_direction = absolute_change <= 0 if wants_down else absolute_change >= 0

    if unit == "percent":
        pct = impact.get("percentage_change")
        achieved_magnitude = abs(pct) if (pct is not None and moved_correct_direction) else 0.0
        needed_magnitude = target_value
        achieved = achieved_magnitude >= target_value
        gap = round(target_value - achieved_magnitude, 2)
        comparison = (
            f"Projected change {'-' if wants_down else '+'}{achieved_magnitude:.1f}% "
            f"vs target {'-' if wants_down else '+'}{target_value:g}%"
        )
    else:
        projected = impact["projected"]
        baseline = impact["baseline"]
        if direction == "below":
            achieved = projected < target_value
        elif direction == "at_most":
            achieved = projected <= target_value
        elif direction == "above":
            achieved = projected > target_value
        else:  # at_least
            achieved = projected >= target_value
        gap = round((projected - target_value) if wants_down else (target_value - projected), 2)
        needed_magnitude = abs(baseline - target_value)
        achieved_magnitude = max(0.0, (baseline - projected) if wants_down else (projected - baseline))
        word = {"below": "below", "above": "above", "at_most": "at most", "at_least": "at least"}[direction]
        comparison = (
            f"Projected level {projected:g} {impact.get('unit', '')} vs target {word} {target_value:g}"
        ).replace("  ", " ")

    status = "projected_target_achieved" if achieved else "projected_target_not_achieved"

    required_budget_estimate = None
    if not achieved and current_budget:
        required_budget_estimate = estimate_required_budget(
            current_budget, needed_magnitude, achieved_magnitude
        )

    return {
        **base,
        "target_gap": gap,
        "target_status": status,
        "comparison": comparison,
        "required_budget_estimate_crore": required_budget_estimate,
    }


def evaluate_target_status(
    indicator_id: Optional[str],
    target_value: Optional[float],
    target_unit: Optional[str],
    impacts: Dict[str, Dict[str, Any]],
    current_budget: Optional[float] = None,
    target_direction: Optional[str] = None,
    target_unit_label: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Baseline vs projected vs target — an OBJECTIVE the policy is
    compared against, never a formula that directly sets quantity
    (spec section 8).

    If this policy's interventions don't move the target indicator at
    all (e.g. a reforestation-only policy against a forest_loss_ha
    target), that is honestly reported as zero progress toward the
    target — not as "no target set".
    """
    if not indicator_id or target_value is None:
        return None

    result = impacts.get(indicator_id)
    if not result:
        base = BASELINE.get(indicator_id)
        indicator_def = INDICATOR_REGISTRY.get(indicator_id)
        if not base or not indicator_def:
            return None
        result = {
            "indicator": indicator_id,
            "unit": indicator_def["unit"],
            "baseline": round(base["value"], 4),
            "projected": round(base["value"], 4),
            "absolute_change": 0.0,
            "percentage_change": 0.0,
            "direction": "unchanged",
        }

    return compare_to_target(
        result, target_value, target_unit, target_direction, target_unit_label, current_budget
    )


# ============================================================
# CANDIDATE POLICY GENERATION  (Phase 5, Phase 20/21 diversity)
# ============================================================

def _primary_coefficient(intervention_id: str, indicator_id: Optional[str]) -> float:
    """
    The intervention's coefficient on the TARGET indicator (primary or
    secondary effect alike). An intervention with no declared effect on
    the target indicator scores 0 — it must never borrow the coefficient
    of some unrelated indicator it happens to be primarily built for.
    With no target indicator at all, fall back to its own primary effect.
    """
    impacts = INTERVENTION_REGISTRY[intervention_id]["impacts"]
    if indicator_id:
        for impact in impacts:
            if impact["indicator"] == indicator_id:
                return impact["coefficient"]
        return 0.0
    for impact in impacts:
        if impact["is_primary"]:
            return impact["coefficient"]
    return impacts[0]["coefficient"] if impacts else 0.0


def _cost_efficiency(intervention_id: str, indicator_id: Optional[str]) -> float:
    """Lower is more cost-efficient: cost per unit of primary effect."""
    coeff = _primary_coefficient(intervention_id, indicator_id)
    if not coeff:
        return float("inf")
    return INTERVENTION_REGISTRY[intervention_id]["cost_per_unit_crore"] / abs(coeff)


def _co_benefit_count(intervention_id: str) -> int:
    return len(INTERVENTION_REGISTRY[intervention_id]["impacts"])


THEME_BY_INDICATOR = {
    "co2_mt": "Emissions Cut", "aqi": "Clean Air", "pm25": "Clean Air",
    "temperature_c": "Urban Cooling", "heat_risk": "Heat Protection",
    "forest_cover_pct": "Forest Restoration", "forest_loss_ha": "Forest Protection",
    "carbon_sequestration": "Carbon Capture", "biodiversity_index": "Biodiversity",
    "water_availability_pct": "Water Security", "groundwater_level": "Groundwater",
    "drought_risk": "Drought Resilience", "flood_risk": "Flood Protection",
    "renewable_pct": "Renewable Energy", "transport_emissions": "Clean Transport",
    "waste_tonnes": "Waste Reduction", "energy_demand": "Energy Saving",
}

# Order in which strategies are considered when two are near-duplicates (earlier wins).
STRATEGY_PRIORITY = ["user_requested", "highest_impact", "cost_efficient"]
MAX_PROBE_SIZE = 3          # largest action-set evaluated while looking for strategies
LEAN_FALLBACK_FRACTION = 0.5


def _theme_of(intervention_id: str) -> str:
    """The theme an action serves = the theme of its PRIMARY modelled effect."""
    impacts = INTERVENTION_REGISTRY[intervention_id]["impacts"]
    primary = next((i for i in impacts if i["is_primary"]), impacts[0])
    return THEME_BY_INDICATOR.get(primary["indicator"]) or INDICATOR_REGISTRY[primary["indicator"]]["name"]


def _action_names(ids: List[str]) -> str:
    names = [PLAIN[i]["theme"] if i in PLAIN else INTERVENTION_REGISTRY[i]["name"] for i in ids]
    names = [n.lower() if k else n for k, n in enumerate(names)]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _improved_count(policy: Dict[str, Any]) -> int:
    return sum(1 for c in policy["co_benefits"] if c["direction"] == "improved")


def _progress(policy: Dict[str, Any]) -> float:
    if policy.get("goal_direction_aligned") is False:
        return 0.0
    """Share of the target covered; with no target, the % improvement of the main measure."""
    value = target_progress(policy)
    if value is not None:
        return value
    if policy.get("target") is not None:
        return 0.0
    impact = policy.get("primary_impact")
    if impact and impact.get("direction") == "improved" and impact.get("percentage_change"):
        return abs(impact["percentage_change"])
    return 0.0


def _fit_key(policy: Dict[str, Any]) -> tuple:
    """Sort by disclosed score, or use provisional metrics before the candidate set is ranked."""
    ranking = policy.get("ranking")
    if ranking:
        return (ranking["score"],)
    progress = _progress(policy)
    has_target = policy.get("target") is not None
    return (
        0 if policy.get("feasible") is False else 1,
        round(min(progress, 100.0) if has_target else progress, 1),
        _improved_count(policy),
        -round(policy["total_cost_crore"], 4),
    )


_RANKING_WEIGHTS = {
    "goal_progress": 40,
    "budget_fit": 25,
    "cost_efficiency": 20,
    "additional_benefits": 10,
    # No validated per-policy duration model exists yet, so deadlines are
    # shown as unassessed and contribute the same neutral value to each policy.
    "deadline_feasibility": 5,
}

_BUDGET_ONLY_WEIGHTS = {
    "budget_fit": 40,
    "cost_efficiency": 30,
    "additional_benefits": 25,
    "deadline_feasibility": 5,
}


def _cost_efficiency_reference(policies: List[Dict[str, Any]]) -> float:
    ratios = []
    for policy in policies:
        progress = (
            target_progress(policy) if policy.get("target") is not None
            else _progress(policy)
        )
        normalized_progress = (
            min(100.0, max(0.0, progress)) if progress is not None else 50.0
        )
        ratios.append(
            normalized_progress / max(policy.get("total_cost_crore") or 0.0, 0.01)
        )
    return max(ratios, default=0.0)


def _ranking_metrics(
    policies: List[Dict[str, Any]],
    budget: Optional[float],
    cost_efficiency_reference: Optional[float] = None,
) -> List[Dict[str, Any]]:
    raw_progress = [
        target_progress(policy) if policy.get("target") is not None else _progress(policy)
        for policy in policies
    ]
    normalized_progress = [
        min(100.0, max(0.0, progress)) if progress is not None else 50.0
        for progress in raw_progress
    ]
    efficiencies = [
        progress / max(policy.get("total_cost_crore") or 0.0, 0.01)
        for policy, progress in zip(policies, normalized_progress)
    ]
    best_efficiency = (
        cost_efficiency_reference
        if cost_efficiency_reference is not None
        else max(efficiencies, default=0.0)
    )
    metrics = []
    for policy, progress, efficiency, normalized in zip(
        policies, raw_progress, efficiencies, normalized_progress
    ):
        co_benefits = policy.get("co_benefits") or []
        improved_share = (
            100.0 * _improved_count(policy) / len(co_benefits) if co_benefits else 50.0
        )
        cost_score = 100.0 * efficiency / best_efficiency if best_efficiency else 50.0
        budget_score = (
            50.0 if budget is None
            else max(0.0, min(100.0, 100.0 * (1.0 - (policy.get("total_cost_crore") or 0.0) / budget)))
            if policy.get("feasible") is not False and budget > 0 else 0.0
        )
        has_target = any(policy.get("target") is not None for policy in policies)
        components = {
            "goal_progress": (
                min(100.0, max(0.0, progress)) if progress is not None else 50.0
            ),
            "budget_fit": budget_score,
            "cost_efficiency": cost_score,
            "additional_benefits": improved_share,
            "deadline_feasibility": 50.0,
        }
        weights = _RANKING_WEIGHTS if has_target else _BUDGET_ONLY_WEIGHTS
        if not has_target:
            components.pop("goal_progress", None)
        components = {key: round(value, 1) for key, value in components.items()}
        score = sum(components[key] * weight / 100.0 for key, weight in weights.items())
        metrics.append({
            "goal_progress_pct": round(max(0.0, progress), 1) if progress is not None else None,
            "goal_progress_per_crore": round(
                normalized / max(policy.get("total_cost_crore") or 0.0, 0.01), 3
            ),
            "cost_efficiency_score": round(cost_score, 1),
            "additional_benefits_score": round(improved_share, 1),
            "budget_fit_score": round(budget_score, 1),
            "deadline_feasibility_score": 50.0,
            "deadline_assessment": "Not individually modelled; timeline is illustrative.",
            "score": round(score, 2),
            "components": components,
            "ranking_mode": "target" if has_target else "budget_only",
            "weights": dict(weights),
        })
    return metrics


def _comparison_sentence(policy: Dict[str, Any], other: Dict[str, Any], relation: str) -> str:
    metrics, other_metrics = policy["ranking"], other["ranking"]
    score_gap = abs(metrics["score"] - other_metrics["score"])
    component_key = max(
        policy.get("ranking", {}).get("weights", _RANKING_WEIGHTS),
        key=lambda key: abs(
            metrics["components"][key] - other_metrics["components"][key]
        ) * policy.get("ranking", {}).get("weights", _RANKING_WEIGHTS).get(key, 0),
    )
    labels = {
        "goal_progress": "goal progress",
        "budget_fit": "budget fit",
        "cost_efficiency": "cost efficiency",
        "additional_benefits": "additional benefits",
        "deadline_feasibility": "deadline feasibility",
    }
    if score_gap < 0.01:
        return f"Tied with #{other_metrics['rank']} on the disclosed ranking; the order is a stable display tie-break."
    component_value = metrics["components"][component_key]
    other_component_value = other_metrics["components"][component_key]
    component_direction = "higher" if component_value > other_component_value else "lower"
    fit_direction = "higher" if metrics["score"] > other_metrics["score"] else "lower"
    return (
        f"Ranks {relation} #{other_metrics['rank']}: total fit "
        f"{metrics['score']:.1f}/100 vs {other_metrics['score']:.1f}/100 "
        f"({score_gap:.1f} points {fit_direction}). The largest weighted difference is "
        f"{labels[component_key]} ({component_direction}: {component_value:.0f} vs "
        f"{other_component_value:.0f})."
    )


def _outcome_vector(policy: Dict[str, Any]) -> Dict[str, float]:
    items = ([policy["primary_impact"]] if policy.get("primary_impact") else []) + list(policy["co_benefits"])
    return {i["indicator"]: (i.get("percentage_change") or 0.0) for i in items}


def _near_duplicate(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Similar actions AND similar cost AND similar modelled results = the same policy in effect."""
    sa, sb = set(a["interventions"]), set(b["interventions"])
    if len(sa & sb) / len(sa | sb) < 0.5:
        return False
    ca, cb = a["total_cost_crore"], b["total_cost_crore"]
    if abs(ca - cb) / max(ca, cb, 1e-9) > 0.05:
        return False
    va, vb = _outcome_vector(a), _outcome_vector(b)
    for key in set(va) | set(vb):
        x, y = va.get(key, 0.0), vb.get(key, 0.0)
        if abs(x - y) > max(3.0, 0.1 * max(abs(x), abs(y))):
            return False
    return True


def _plan_strategies(
    pool: List[str],
    requested: List[str],
    budget: Optional[float],
    indicator: Optional[str],
    target_value: Optional[float],
    target_unit: Optional[str],
    requirement: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Distinct strategies chosen from REAL calculated outcomes. Every action-set of
    up to MAX_PROBE_SIZE actions is run through the same cost and impact model,
    then each strategy picks what it is best at: most impact, least cost, widest
    benefits, one theme, a spread across themes, or exactly what the user asked
    for. Nothing is a fixed list — a different city target, budget or action pool
    changes which sets win.
    """
    probes: Dict[frozenset, Dict[str, Any]] = {}
    for size in range(1, min(MAX_PROBE_SIZE, len(pool)) + 1):
        for combo in combinations(pool, size):
            stub = {"strategy": "probe", "name": "probe", "description": "", "interventions": list(combo)}
            probes[frozenset(combo)] = _build_policy(
                stub, budget, indicator, target_value, target_unit, requirement=requirement
            )

    def ordered(key: frozenset) -> List[str]:
        return [i for i in pool if i in key]

    best_first = sorted(probes, key=lambda k: _fit_key(probes[k]), reverse=True)
    has_target = target_value is not None and indicator is not None
    strategies: List[Dict[str, Any]] = []

    # 1. exactly what the user asked for
    wanted = [i for i in requested if i in pool]
    if wanted:
        strategies.append({
            "strategy": "user_requested", "name": "Your Requested Mix", "approach": "Your choice",
            "description": f"Exactly the actions you asked for: {_action_names(wanted)}.",
            "interventions": wanted,
        })

    # 2. strongest effect on the goal (full budget)
    top = best_first[0]
    if _progress(probes[top]) > 0:
        strategies.append({
            "strategy": "highest_impact", "name": "Highest-Impact Plan", "approach": "Highest impact",
            "description": f"Puts the whole budget into the actions with the strongest modelled effect on your goal: {_action_names(ordered(top))}.",
            "interventions": ordered(top),
        })

    # 3. cost-efficient: reach the target for the least money, else the best result per rupee at lower spend
    if budget is not None:
        reaching = [k for k in probes if has_target and _progress(probes[k]) >= 100 and probes[k]["feasible"]]
        chosen_fraction = None
        if reaching:
            def needed_cost(k):
                return probes[k]["total_cost_crore"] * min(1.0, 100.0 / _progress(probes[k]))
            pick = min(reaching, key=lambda k: (round(needed_cost(k), 2), -_improved_count(probes[k])))
            fraction = min(1.0, 100.0 / _progress(probes[pick]))
            for _ in range(40):  # nudge up until the floored quantities really reach the target
                trial = _build_policy(
                    {"strategy": "probe", "name": "probe", "description": "", "interventions": ordered(pick)},
                    budget, indicator, target_value, target_unit, requirement=requirement, spend_fraction=fraction)
                if _progress(trial) >= 100 or fraction >= 1.0:
                    break
                fraction = min(1.0, fraction * 1.01)
            chosen_fraction = fraction
            text = (f"Reaches your target for the lowest estimated cost, using only about "
                    f"{fraction * 100:.0f}% of your budget: {_action_names(ordered(pick))}.")
        else:
            useful = [k for k in probes if _progress(probes[k]) > 0]
            if useful:
                pick = max(useful, key=lambda k: (round(_progress(probes[k]) / max(probes[k]["total_cost_crore"], 1e-9), 6), -len(k)))
                chosen_fraction = LEAN_FALLBACK_FRACTION
                text = (f"Spends about half of your budget on {_action_names(ordered(pick))}, the actions that give the most result for each rupee.")
        if chosen_fraction is not None and chosen_fraction < 0.999:
            strategies.append({
                "strategy": "cost_efficient", "name": "Cost-Efficient Plan", "approach": "Lowest cost",
                "description": text, "interventions": ordered(pick), "spend_fraction": chosen_fraction,
            })

    # 4. one theme at a time (e.g. Forest Protection, Biodiversity, Renewable Energy)
    themes: Dict[str, List[str]] = {}
    for iid in pool:
        themes.setdefault(_theme_of(iid), []).append(iid)
    if len(themes) > 1:
        for theme, ids in themes.items():
            chosen = sorted(ids, key=lambda i: _fit_key(probes[frozenset([i])]), reverse=True)[:MAX_PROBE_SIZE]
            strategies.append({
                "strategy": "theme_" + theme.lower().replace(" ", "_"), "name": f"{theme}-Focused Plan",
                "approach": f"{theme} focus",
                "description": f"Concentrates the budget on {theme.lower()} through {_action_names([i for i in pool if i in chosen])}.",
                "interventions": [i for i in pool if i in chosen],
                "theme": theme,
            })

        # 5. a spread: the best action from each theme
        spread = [max(ids, key=lambda i: _fit_key(probes[frozenset([i])])) for ids in themes.values()]
        spread = sorted(spread, key=lambda i: _fit_key(probes[frozenset([i])]), reverse=True)[:4]
        if len(spread) > 1:
            strategies.append({
                "strategy": "balanced", "name": "Balanced Plan", "approach": "Balanced",
                "description": f"Spreads the budget across {len(spread)} different kinds of action: {_action_names([i for i in pool if i in spread])}.",
                "interventions": [i for i in pool if i in spread],
            })

    # 6. widest benefits
    wide = max(probes, key=lambda k: (_improved_count(probes[k]), round(_progress(probes[k]), 1), -len(k)))
    if _improved_count(probes[wide]) > 0:
        strategies.append({
            "strategy": "multi_benefit", "name": "Multi-Benefit Plan", "approach": "Widest benefits",
            "description": f"Chosen to improve the most areas at once ({_improved_count(probes[wide])} besides your main goal): {_action_names(ordered(wide))}.",
            "interventions": ordered(wide),
        })

    # 7. the single best action, as the simplest possible plan
    single = next((k for k in best_first if len(k) == 1), None)
    if single is not None:
        iid = ordered(single)[0]
        strategies.append({
            "strategy": f"single_{iid}", "name": f"{INTERVENTION_REGISTRY[iid]['name']} Only",
            "approach": "Single action",
            "description": f"The simplest option: uses only {_action_names([iid])}.",
            "interventions": [iid],
        })
    return strategies


def _target_phrase(goal: Dict[str, Any]) -> str:
    value = goal.get("target_value")
    if value is None:
        return ""
    if goal.get("target_unit") == "percent":
        return f" by {value:g}%"
    word = {"below": "below", "above": "above", "at_most": "to at most", "at_least": "to at least"}.get(
        goal.get("target_direction") or "", "to"
    )
    label = goal.get("target_unit_label")
    unit = "%" if label == "%" else (f" {label}" if label else "")
    return f" {word} {value:g}{unit}"


def _objective_text(requirement: Dict[str, Any]) -> str:
    goal = requirement.get("goal") or {}
    if goal.get("target_value") is None:
        return "No specific target provided. This plan explores what can be achieved within your budget."
    indicator = INDICATOR_REGISTRY.get(goal.get("indicator") or "")
    subject = indicator["name"] if indicator else (requirement.get("domain") or "climate").replace("_", " ")
    action = goal.get("action") or goal.get("goal_action") or "improve"
    direction = goal.get("target_direction")
    if action == "improve":
        action = "reduce" if direction in ("decrease", "below", "at_most") or (indicator and indicator["direction"] == "lower_is_better") else "increase"
    baseline = goal.get("baseline_value")
    phrase = _target_phrase(goal)
    if baseline is not None and goal.get("target_value") is not None and goal.get("target_unit") != "percent":
        target_direction = goal.get("target_direction")
        qualifier = {"below": "below ", "at_most": "at most ", "above": "above ", "at_least": "at least "}.get(target_direction, "")
        phrase = f" from {baseline:g} to {qualifier}{goal['target_value']:g} {goal.get('target_unit_label') or (indicator['unit'] if indicator else '')}"
    text = f"{action.capitalize()} {subject}{phrase}"
    if requirement.get("location"):
        text += f" in {requirement['location']}"
    if requirement.get("deadline"):
        text += f" by {requirement['deadline']}"
    return text


def _direction_alignment(requirement: Dict[str, Any], impact: Optional[Dict[str, Any]]) -> Optional[bool]:
    if not impact:
        return None
    goal = requirement.get("goal") or {}
    direction = goal.get("target_direction")
    action = goal.get("action")
    if direction in ("above", "at_least", "increase"):
        wants_down = False
    elif direction in ("below", "at_most", "decrease") or action == "reduce":
        wants_down = True
    else:
        indicator = INDICATOR_REGISTRY.get(impact.get("indicator") or "")
        wants_down = bool(indicator and indicator["direction"] == "lower_is_better")
    delta = impact.get("absolute_change")
    if delta is None or delta == 0:
        return True
    return (delta < 0) == wants_down


def _feasibility(total_cost: float, budget: Optional[float]) -> Dict[str, Any]:
    """Judged on unrounded values; presentation rounding never changes the verdict."""
    if budget is None:
        return {
            "status": "no_budget_given",
            "label": "Estimated cost (no budget stated)",
            "within_budget": None,
            "budget_crore": None,
            "estimated_cost_crore": total_cost,
            "headroom_crore": None,
        }
    within = total_cost <= budget + FEASIBILITY_EPSILON_CRORE
    return {
        "status": "within_budget" if within else "exceeds_budget",
        "label": "Within budget" if within else "Exceeds budget",
        "within_budget": within,
        "budget_crore": budget,
        "estimated_cost_crore": total_cost,
        "headroom_crore": budget - total_cost,
    }


def _build_policy(
    strategy: Dict[str, Any],
    budget: Optional[float],
    indicator: Optional[str],
    target_value: Optional[float],
    target_unit: Optional[str],
    requirement: Optional[Dict[str, Any]] = None,
    spend_fraction: float = 1.0,
) -> Dict[str, Any]:
    requirement = requirement or {}
    goal = requirement.get("goal") or {}
    ids = strategy["interventions"]
    # spend_fraction < 1 spends only part of the budget (a lean strategy);
    # feasibility is still judged against the FULL budget the user stated.
    per_head_budget = (budget * spend_fraction / len(ids)) if budget is not None else None

    allocations = [determine_feasible_quantity(iid, per_head_budget) for iid in ids]
    total_cost = calculate_policy_cost(allocations)
    baseline_overrides = {indicator: goal.get("baseline_value")} if indicator and goal.get("baseline_source") == "user_provided" else None
    impacts = project_indicator_changes(allocations, baseline_overrides)

    target_status = evaluate_target_status(
        indicator, target_value, target_unit, impacts, current_budget=budget,
        target_direction=goal.get("target_direction"),
        target_unit_label=goal.get("target_unit_label"),
    )
    primary_impact = impacts.get(indicator) if indicator else None
    direction_aligned = _direction_alignment(requirement, primary_impact)
    co_benefits = [v for k, v in impacts.items() if k != indicator]

    feasibility = _feasibility(total_cost, budget)
    feasible = True if budget is None else feasibility["within_budget"]

    assumptions = [a["assumption"] for a in allocations if a.get("assumption")]
    assumptions += [
        "Impacts are a single-step LINEAR projection from configured model-assumption "
        "coefficients (see docs/POLICY_ENGINE_V2.md) — not validated forecasts.",
        "Costs use configured per-unit cost assumptions, not procurement quotes.",
    ]
    if budget is None:
        assumptions.append(
            "No budget was stated; costs are estimates at a default deployment level, "
            "not a user budget."
        )

    start_year = date.today().year
    deadline = requirement.get("deadline")

    objective = _objective_text(requirement)
    if target_value is not None and direction_aligned is False:
        metric_name = INDICATOR_REGISTRY.get(indicator or "", {}).get("name", "the requested measure")
        observed = "lower" if primary_impact and primary_impact.get("absolute_change", 0) < 0 else "higher"
        requested = "increase" if goal.get("target_direction") in ("above", "at_least", "increase") or goal.get("action") == "increase" else "reduce"
        objective = f"This option moves {metric_name} {observed}; it does not meet the requested {requested} target."

    policy = {
        # ---- identity / framing ----
        "policy_id": f"candidate:{strategy['strategy']}",  # replaced by the DB id when persisted
        "strategy": strategy["strategy"],
        "spend_fraction": spend_fraction,
        "approach": strategy.get("approach"),
        "theme": strategy.get("theme"),
        "target_indicator": indicator,
        "name": strategy["name"],
        "title": strategy["name"],
        "description": strategy["description"],
        "objective": objective,
        "goal_direction_aligned": direction_aligned,
        "domain": requirement.get("domain"),
        "policy_mode": "target" if target_value is not None else "budget_only",
        "structured_requirement": requirement,
        # ---- target (value, unit and direction always together) ----
        "target": target_value,
        "target_unit": (target_status or {}).get("target_unit", target_unit),
        "target_direction": (target_status or {}).get("target_direction"),
        "target_unit_label": goal.get("target_unit_label"),
        "target_gap": (target_status or {}).get("target_gap"),
        # ---- what the policy consists of ----
        "interventions": list(ids),
        "allocations": allocations,
        # ---- money (unrounded; round only for display) ----
        "total_cost_crore": total_cost,
        "total_cost": total_cost,
        "budget": budget,
        "feasible": feasible,
        "feasibility": feasibility,
        # ---- impact ----
        "primary_impact": primary_impact,
        "projected_impact": primary_impact,
        "impact_unit": primary_impact["unit"] if primary_impact else None,
        "co_benefits": co_benefits,
        "target_status": target_status,
        # ---- delivery context ----
        "timeline": {
            "start_year": start_year,
            "deadline_year": deadline,
            "years_available": (deadline - start_year) if deadline else None,
        },
        "risks": build_risks(ids),
        "assumptions": assumptions,
    }
    policy["validation"] = validate_policy(policy)
    policy["evaluation"] = evaluate_policy(policy)
    return policy


def validate_policy(policy: Dict[str, Any]) -> Dict[str, Any]:
    issues: List[str] = []
    for alloc in policy["allocations"]:
        definition = INTERVENTION_REGISTRY[alloc["intervention_id"]]
        if alloc["quantity"] < definition["min_quantity"]:
            issues.append(f"{alloc['intervention_id']}: quantity below minimum")
        if alloc["quantity"] > definition["max_quantity"] + 1e-6:
            issues.append(f"{alloc['intervention_id']}: quantity exceeds maximum")
    return {"valid": not issues, "issues": issues}


def evaluate_policy(policy: Dict[str, Any]) -> Dict[str, Any]:
    """
    Exposes the DIMENSIONS a person needs to compare policies —
    deliberately NOT a single hidden composite score (spec section 22).
    """
    improved_co_benefits = [
        c for c in policy["co_benefits"] if c["direction"] == "improved"
    ]
    worsened_co_benefits = [
        c for c in policy["co_benefits"] if c["direction"] == "worsened"
    ]

    return {
        "feasibility": (
            "no budget stated (estimated cost only)"
            if policy["feasibility"]["status"] == "no_budget_given"
            else ("feasible" if policy["feasible"] else "exceeds stated budget")
        ),
        "cost_crore": policy["total_cost_crore"],
        "target_achievement": (
            policy["target_status"]["target_status"]
            if policy["target_status"]
            else "no explicit target set"
        ),
        "primary_indicator_direction": (
            policy["primary_impact"]["direction"] if policy["primary_impact"] else None
        ),
        "co_benefit_count": len(improved_co_benefits),
        "co_benefit_indicators": [c["indicator"] for c in improved_co_benefits],
        "negative_side_effect_count": len(worsened_co_benefits),
        "negative_side_effect_indicators": [c["indicator"] for c in worsened_co_benefits],
    }


def _focus_name(policy: Dict[str, Any]) -> str:
    impact = policy.get("primary_impact")
    if impact and impact.get("indicator") in INDICATOR_REGISTRY:
        name = INDICATOR_REGISTRY[impact["indicator"]]["name"]
        return " ".join(w if (any(c.isdigit() for c in w) or (w.isupper() and len(w) > 1)) else w.lower() for w in name.split())
    return "your goal"


def _amount_phrase(policy: Dict[str, Any], value: float) -> str:
    """How much a policy does for the goal, in the user's own terms."""
    if policy.get("target") is not None:
        return f"about {min(value, 100.0):.0f}% of your target"
    change = _change_text(policy["primary_impact"]) if policy.get("primary_impact") else None
    return f"{_focus_name(policy)}: {change}" if change else f"little change in {_focus_name(policy)}"


_BEST_FOR = {
    "user_requested": "Doing exactly what you asked for.",
    "highest_impact": "Getting as close to your goal as possible.",
    "cost_efficient": "Limited budgets, or reaching your goal at the lowest cost.",
    "multi_benefit": "Wanting wider benefits beyond your main goal.",
    "balanced": "A mix of benefits across different areas.",
}


def _best_for(policy) -> str:
    role = policy["strategy"]
    if role.startswith("theme_") and policy.get("theme"):
        return f"Putting {policy['theme'].lower()} first."
    if role.startswith("single_"):
        return "A simple, focused programme that is easy to manage."
    return _BEST_FOR.get(role, "A different mix of actions for your goal.")


def _trade_off(policy, stats) -> str:
    cost, budget, role = policy["total_cost_crore"], policy.get("budget"), policy["strategy"]
    progress, improved = _progress(policy), _improved_count(policy)
    if policy["feasible"] is False and budget is not None:
        return f"Goes above your budget by {format_inr(cost - budget)}."
    if role == "cost_efficient" and stats["max_progress"] > progress + 1:
        return f"Lower overall impact: {_amount_phrase(policy, progress)}, compared with {_amount_phrase(policy, stats['max_progress'])} for the highest-impact option."
    if role.startswith("theme_") and stats["max_improved"] > improved:
        return f"Narrower focus: improves {improved} other area{'s' if improved != 1 else ''}, compared with {stats['max_improved']} for the broadest option."
    if role == "balanced":
        return "The budget is spread across several kinds of action, so each one gets less."
    if role.startswith("single_"):
        return "Relies on one action, so benefits outside it are limited."
    largest = max(policy["allocations"], key=lambda a: a["cost_crore"], default=None)
    if largest and largest["intervention_id"] in PLAIN:
        watch = PLAIN[largest["intervention_id"]]["watch"][0]
        if budget is not None and cost >= budget * 0.999:
            return "Uses the whole budget, and " + watch[0].lower() + watch[1:].rstrip(".") + "."
        return watch
    return "Costs and results are estimates and should be re-checked in detailed planning."


def _build_card(policy, stats) -> Dict[str, Any]:
    """What a policy card shows, taken from the policy's own numbers (no generic filler)."""
    rating = rate_impact(policy)
    progress, improved, cost = _progress(policy), _improved_count(policy), policy["total_cost_crore"]
    badges = []
    if stats["max_progress"] > stats["min_progress"] and progress >= stats["max_progress"] - 1e-9 and progress > 0 and stats["n_top_progress"] <= 2:
        badges.append("Highest impact")
    if stats["min_cost"] < stats["max_cost"] and cost <= stats["min_cost"] + 1e-9 and stats["n_min_cost"] == 1:
        badges.append("Lowest cost")
    if stats["max_improved"] > stats["min_improved"] and improved == stats["max_improved"] and stats["n_top_improved"] <= 2:
        badges.append("Most extra benefits")
    return {
        "approach": policy.get("approach"),
        "one_liner": policy["description"],
        "main_actions": [PLAIN[i]["theme"] if i in PLAIN else INTERVENTION_REGISTRY[i]["name"] for i in policy["interventions"]],
        "cost_text": format_inr(cost),
        "budget_status": policy["feasibility"]["label"],
        "impact_level": rating["level"],
        "impact_note": rating["note"],
        "best_for": _best_for(policy),
        "trade_off": _trade_off(policy, stats),
        "badges": badges,
    }


def rank_candidates(
    policies: List[Dict[str, Any]],
    requirement: Dict[str, Any],
    cost_efficiency_reference: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Orders policies by the disclosed weighted score and attaches each policy's
    score breakdown and comparisons with its adjacent ranked options.
    """
    if not policies:
        return []
    budget = (requirement.get("budget") or {}).get("value")
    metrics = _ranking_metrics(policies, budget, cost_efficiency_reference)
    for policy, data in zip(policies, metrics):
        policy["ranking"] = data
    ordered = sorted(policies, key=_fit_key, reverse=True)
    progresses = [_progress(p) for p in ordered]
    costs = [p["total_cost_crore"] for p in ordered]
    improved = [_improved_count(p) for p in ordered]
    stats = {
        "max_progress": max(progresses), "min_progress": min(progresses),
        "max_cost": max(costs), "min_cost": min(costs),
        "max_improved": max(improved), "min_improved": min(improved),
        "n_top_progress": sum(1 for x in progresses if x >= max(progresses) - 1e-9),
        "n_min_cost": sum(1 for x in costs if x <= min(costs) + 1e-9),
        "n_top_improved": sum(1 for x in improved if x == max(improved)),
    }
    rank = 0
    previous_score = None
    for index, policy in enumerate(ordered, start=1):
        score = policy["ranking"]["score"]
        if previous_score is None or score != previous_score:
            rank = index
        previous_score = score
        policy["ranking"]["rank"] = rank
        policy["ranking"]["of"] = len(ordered)

    for index, policy in enumerate(ordered, start=1):
        score = policy["ranking"]["score"]
        above = ordered[index - 2] if index > 1 else None
        below = ordered[index] if index < len(ordered) else None
        if above is None:
            reason = (
                f"Highest overall fit ({score:.1f}/100). "
                + ("The options are ranked by affordability, cost-effectiveness, and additional benefits."
                   if policy["ranking"].get("ranking_mode") == "budget_only"
                   else "The ranking balances target progress, budget fit, cost efficiency, additional benefits, and deadline feasibility.")
            )
        elif score == above["ranking"]["score"]:
            reason = f"Tied with #{above['ranking']['rank']} on the disclosed overall ranking."
        else:
            reason = _comparison_sentence(policy, above, "below")
        policy["ranking"]["reason"] = reason
        policy["ranking"]["comparison_above"] = (
            _comparison_sentence(policy, above, "below") if above else None
        )
        policy["ranking"]["comparison_below"] = (
            _comparison_sentence(policy, below, "above") if below else None
        )
        policy["ranking"]["goal_progress_label"] = (
            "of target" if policy.get("target") is not None
            else "not used; budget-only ranking"
        )
        policy["card"] = _build_card(policy, stats)
    return ordered


def generate_candidate_policies(
    requirement: Dict[str, Any],
    num_candidates: int = DEFAULT_NUM_CANDIDATES,
) -> Dict[str, Any]:
    """
    Main entry point: structured_requirement -> {"supported": True,
    "domain": ..., "candidates": [...]} or {"supported": False,
    "reason": ...}. Candidates come back RANKED (best fit first), each with a
    plain reason for its rank. Never a fixed catalogue — strategies are chosen
    from the model's own outcomes for this requirement.
    """
    validation = validate_requirement(requirement)
    if not validation["ok"]:
        return {"supported": False, "reason": validation["reason"]}

    pool = validation["pool"]
    goal = requirement.get("goal") or {}
    budget = (requirement.get("budget") or {}).get("value")
    indicator = goal.get("indicator")
    target_value = goal.get("target_value")
    target_unit = goal.get("target_unit")
    requested = requirement.get("requested_interventions") or []

    strategy_defs = _plan_strategies(
        pool, requested, budget, indicator, target_value, target_unit, requirement
    )

    candidates: List[Dict[str, Any]] = []
    seen_outcomes = set()

    for strategy in strategy_defs:
        fraction = strategy.get("spend_fraction", 1.0)
        policy = _build_policy(
            strategy, budget, indicator, target_value, target_unit,
            requirement=requirement, spend_fraction=fraction,
        )

        # Same actions at the same spend is the same strategy however it is labelled.
        if any(
            set(c["interventions"]) == set(policy["interventions"]) and abs(c["spend_fraction"] - fraction) < 1e-9
            for c in candidates
        ):
            continue
        # Different strategies that model to the same outcome.
        outcome_key = _outcome_signature(policy)
        if outcome_key in seen_outcomes:
            continue
        # Similar actions, cost AND results: the earlier (higher-priority) one stays.
        if any(_near_duplicate(policy, c) for c in candidates):
            continue

        seen_outcomes.add(outcome_key)
        candidates.append(policy)

    best = candidates[:]
    budget_value = (requirement.get("budget") or {}).get("value")
    cost_efficiency_reference = _cost_efficiency_reference(best)
    for policy, metrics in zip(
        best, _ranking_metrics(best, budget_value, cost_efficiency_reference)
    ):
        policy["ranking"] = metrics
    best = sorted(best, key=_fit_key, reverse=True)[:num_candidates]
    return {
        "supported": True,
        "domain": requirement["domain"],
        "indicator": indicator,
        "unsupported_requests": requirement.get("unsupported_requests") or [],
        "candidates": rank_candidates(
            best, requirement, cost_efficiency_reference=cost_efficiency_reference
        ),
    }
