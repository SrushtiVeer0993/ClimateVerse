"""
Multi-domain Impact Engine (Phase 8).

Turns a REAL simulated timeline (app/simulation_v2/engine.py — baseline
= year 0, projected = the final simulated year) into the baseline-vs-
projected comparison the spec defines (section 16), for the target
indicator AND every co-benefit indicator any of the policy's
interventions can affect — not just the one metric the user asked
about ("Do not only calculate the user's target metric").

This supersedes app/policy_engine_v2.py's `project_indicator_changes`/
`evaluate_target_status` for anything that has an actual simulated
timeline to work from — those stay in policy_engine_v2.py because
they're needed BEFORE a timeline exists (to cheaply rank 5-8
candidates against each other). Once one candidate is chosen and
simulated, THIS module is the authoritative source of "baseline",
"projected", "target_status" and the co-benefit list.
"""
from typing import Any, Dict, List, Optional

from app.climate_knowledge import INDICATOR_REGISTRY, INTERVENTION_REGISTRY
from app.policy_engine_v2 import estimate_required_budget


def compute_indicator_impact(
    timeline: List[Dict[str, Any]],
    indicator_id: str,
) -> Optional[Dict[str, Any]]:
    """Baseline (year 0) vs projected (final simulated year) for ONE indicator."""
    if not timeline or indicator_id not in INDICATOR_REGISTRY:
        return None

    baseline = timeline[0].get(indicator_id)
    projected = timeline[-1].get(indicator_id)
    if baseline is None or projected is None:
        return None

    absolute_change = round(projected - baseline, 4)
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
        "unit": INDICATOR_REGISTRY[indicator_id]["unit"],
        "baseline": round(baseline, 4),
        "projected": round(projected, 4),
        "absolute_change": absolute_change,
        "percentage_change": percentage_change,
        "direction": direction,
    }


def compute_target_status(
    impact: Dict[str, Any],
    target_value: Optional[float],
    target_unit: Optional[str],
    current_budget: Optional[float] = None,
    target_direction: Optional[str] = None,
    target_unit_label: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Delegates to the ONE comparator in policy_engine_v2 (percent change vs absolute level)."""
    from app.policy_engine_v2 import compare_to_target

    return compare_to_target(
        impact, target_value, target_unit, target_direction, target_unit_label, current_budget
    )


def _zero_impact(timeline: List[Dict[str, Any]], indicator_id: str) -> Dict[str, Any]:
    """An honest zero-change impact for a target the policy doesn't touch at all."""
    baseline = timeline[0].get(indicator_id) if timeline else None
    return {
        "indicator": indicator_id,
        "unit": INDICATOR_REGISTRY[indicator_id]["unit"],
        "baseline": baseline,
        "projected": baseline,
        "absolute_change": 0.0,
        "percentage_change": 0.0,
        "direction": "unchanged",
    }


def affected_indicators(allocations: List[Dict[str, Any]]) -> List[str]:
    """Every indicator any of the policy's interventions declare an impact on."""
    ids = set()
    for alloc in allocations:
        definition = INTERVENTION_REGISTRY.get(alloc.get("intervention_id"))
        if not definition:
            continue
        for impact in definition["impacts"]:
            ids.add(impact["indicator"])
    return sorted(ids)


def compute_full_impact(
    timeline: List[Dict[str, Any]],
    allocations: List[Dict[str, Any]],
    target_indicator: Optional[str] = None,
    target_value: Optional[float] = None,
    target_unit: Optional[str] = None,
    current_budget: Optional[float] = None,
    target_direction: Optional[str] = None,
    target_unit_label: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Main entry point. Returns:

        {
          "target_impact": {...baseline/projected/target_status...} | None,
          "co_benefits": [...every OTHER affected indicator's impact...],
          "improved_co_benefits": [...subset that improved...],
          "worsened_co_benefits": [...subset that worsened...],
        }
    """
    target_impact = None
    if target_indicator and target_indicator in INDICATOR_REGISTRY:
        base_impact = compute_indicator_impact(timeline, target_indicator)
        if base_impact is None:
            base_impact = _zero_impact(timeline, target_indicator)
        target_impact = compute_target_status(
            base_impact, target_value, target_unit, current_budget=current_budget,
            target_direction=target_direction, target_unit_label=target_unit_label,
        )
        if target_impact is None:
            # No target_value was given — still report the projection itself.
            target_impact = base_impact

    co_benefits = []
    for indicator_id in affected_indicators(allocations):
        if indicator_id == target_indicator:
            continue
        impact = compute_indicator_impact(timeline, indicator_id)
        if impact:
            co_benefits.append(impact)

    return {
        "target_impact": target_impact,
        "co_benefits": co_benefits,
        "improved_co_benefits": [c for c in co_benefits if c["direction"] == "improved"],
        "worsened_co_benefits": [c for c in co_benefits if c["direction"] == "worsened"],
    }
