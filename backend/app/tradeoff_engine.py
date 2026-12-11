"""
Trade-off Engine (Phase 10).

Structures a candidate policy's BENEFITS, COSTS, RISKS and TRADE-OFFS
(spec section 17) from real data already computed elsewhere —
app/policy_engine_v2.py (allocations, total_cost_crore, validation) and
app/impact_engine_v2.py (target_impact, co_benefits) — never invents a
number or a risk that isn't traceable to one of those. Negative impacts
are never hidden: `environmental_side_effects` is always populated from
`worsened_co_benefits`, even when it makes the policy look worse.
"""
from typing import Any, Dict, List, Optional

from app.climate_knowledge import INTERVENTION_REGISTRY


def _format_impact(impact: Dict[str, Any]) -> str:
    if impact.get("percentage_change") is not None:
        return f"{impact['indicator']}: {impact['direction']} ({impact['percentage_change']}%)"
    return f"{impact['indicator']}: {impact['direction']}"


def _benefits(
    target_impact: Optional[Dict[str, Any]], co_benefits: List[Dict[str, Any]]
) -> Dict[str, Any]:
    primary = None
    if target_impact and target_impact.get("direction") == "improved":
        primary = _format_impact(target_impact)

    secondary = [_format_impact(c) for c in co_benefits if c["direction"] == "improved"]

    return {"primary": primary, "secondary": secondary}


def _costs(allocations: List[Dict[str, Any]], total_cost_crore: float) -> Dict[str, Any]:
    resource_requirements = []
    for alloc in allocations:
        definition = INTERVENTION_REGISTRY.get(alloc.get("intervention_id"))
        if not definition:
            continue
        resource_requirements.append(
            f"{alloc['quantity']:,} {alloc['unit']} of {definition['name']}"
        )

    return {
        "financial_cost_crore": total_cost_crore,
        "resource_requirements": resource_requirements,
    }


def _capacity_utilization(allocations: List[Dict[str, Any]]) -> Optional[float]:
    loads = []
    for alloc in allocations:
        definition = INTERVENTION_REGISTRY.get(alloc.get("intervention_id"))
        if not definition or not definition["max_quantity"]:
            continue
        loads.append(alloc["quantity"] / definition["max_quantity"])
    return round(sum(loads) / len(loads), 2) if loads else None


def _risks(
    allocations: List[Dict[str, Any]],
    co_benefits: List[Dict[str, Any]],
    validation_issues: List[str],
) -> Dict[str, Any]:
    capacity_utilization = _capacity_utilization(allocations)

    if capacity_utilization is None:
        implementation_difficulty = "unknown"
    elif capacity_utilization >= 0.7:
        implementation_difficulty = "high"
    elif capacity_utilization >= 0.3:
        implementation_difficulty = "moderate"
    else:
        implementation_difficulty = "low"

    environmental_side_effects = [
        _format_impact(c) for c in co_benefits if c["direction"] == "worsened"
    ]

    social_economic_concerns = list(validation_issues)
    if implementation_difficulty == "high":
        social_economic_concerns.append(
            "Large-scale deployment relative to feasible capacity may face "
            "implementation/accessibility friction"
        )

    return {
        "implementation_difficulty": implementation_difficulty,
        "capacity_utilization": capacity_utilization,
        "environmental_side_effects": environmental_side_effects,
        "social_economic_concerns": social_economic_concerns,
    }


def _trade_offs(
    target_impact: Optional[Dict[str, Any]],
    improved_co_benefits: List[Dict[str, Any]],
    worsened_co_benefits: List[Dict[str, Any]],
    total_cost_crore: float,
) -> List[str]:
    trade_offs = []

    if (
        total_cost_crore
        and target_impact
        and target_impact.get("direction") == "improved"
        and target_impact.get("percentage_change") is not None
    ):
        trade_offs.append(
            f"₹{total_cost_crore:,.1f} crore invested for a "
            f"{abs(target_impact['percentage_change'])}% projected improvement "
            f"in {target_impact['indicator']} (benefits vs. cost)"
        )

    if worsened_co_benefits:
        trade_offs.append(
            "Gains on the target indicator come alongside projected "
            "declines elsewhere (environmental vs. economic/other effects): "
            + ", ".join(c["indicator"] for c in worsened_co_benefits)
        )

    if improved_co_benefits:
        trade_offs.append(
            "Upfront cost is offset over time by co-benefits that build up "
            "gradually across the simulation window (short-term cost vs. "
            "long-term benefit): " + ", ".join(c["indicator"] for c in improved_co_benefits)
        )

    if target_impact and target_impact.get("target_status") == "projected_target_not_achieved":
        shortfall_msg = (
            f"Projected progress on {target_impact['indicator']} falls short of "
            f"the stated target by {target_impact.get('target_gap')} "
            f"{target_impact.get('target_unit', 'percent')}"
        )
        required_budget = target_impact.get("required_budget_estimate_crore")
        if required_budget:
            shortfall_msg += (
                f" — reaching it would need an estimated ₹{required_budget:,.1f} "
                "crore (a rough linear estimate, not a guarantee)"
            )
        else:
            shortfall_msg += " — consider a larger budget or a complementary policy"
        trade_offs.append(shortfall_msg)

    if not trade_offs:
        trade_offs.append("No significant trade-offs identified among the modeled indicators")

    return trade_offs


def analyze_tradeoffs(
    candidate: Dict[str, Any],
    impact: Dict[str, Any],
) -> Dict[str, Any]:
    """
    candidate: a policy_engine_v2 candidate dict (allocations,
        total_cost_crore, validation)
    impact: app/impact_engine_v2.py's compute_full_impact() output
        (target_impact, co_benefits, improved_co_benefits, worsened_co_benefits)
    """
    allocations = candidate.get("allocations", [])
    total_cost = candidate.get("total_cost_crore", 0)
    validation_issues = (candidate.get("validation") or {}).get("issues", [])

    target_impact = impact.get("target_impact")
    co_benefits = impact.get("co_benefits", [])
    improved = impact.get("improved_co_benefits", [])
    worsened = impact.get("worsened_co_benefits", [])

    return {
        "benefits": _benefits(target_impact, co_benefits),
        "costs": _costs(allocations, total_cost),
        "risks": _risks(allocations, co_benefits, validation_issues),
        "trade_offs": _trade_offs(target_impact, improved, worsened, total_cost),
    }
