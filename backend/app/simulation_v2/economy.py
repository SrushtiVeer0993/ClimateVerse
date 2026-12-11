"""
Economy (cross-cutting): gdp_billion_usd, employment_index.

No intervention in the registry is tagged simulation_module="economy"
— these two indicators aren't a distinct climate domain, they're
cross-cutting outcomes. Their autonomous drift is generic background
growth (demo assumption matching the old app/simulation.py's ~5.5%
GDP growth figure). Their intervention effect is likewise generic:
any policy's incremental SPEND this year gives a small GDP/employment
bump, on top of whatever domain-specific environmental effects that
spend's interventions already have via their own registry impacts
(the Intervention registry doesn't model economic impact per
intervention yet — this is a placeholder until it does).
"""
from typing import Any, Dict, List

MODULE_NAME = "economy"

# Demo coefficients: ₹1 crore of incremental annual policy spend ->
# this much GDP ($bn) / employment-index bump. Not sourced from any
# economic model.
GDP_PER_CRORE_SPEND = 0.0008
EMPLOYMENT_PER_CRORE_SPEND = 0.0006


def autonomous_drift(state: Dict[str, float], year_index: int) -> Dict[str, float]:
    gdp = state.get("gdp_billion_usd", 0.0)
    employment = state.get("employment_index", 0.0)
    return {
        "gdp_billion_usd": gdp * 0.02,
        "employment_index": employment * 0.005,
    }


def intervention_effects(
    allocations: List[Dict[str, Any]], delta_fraction: float
) -> Dict[str, float]:
    incremental_spend = sum(
        alloc.get("cost_crore", 0.0) * delta_fraction for alloc in allocations
    )
    if not incremental_spend:
        return {}
    return {
        "gdp_billion_usd": incremental_spend * GDP_PER_CRORE_SPEND,
        "employment_index": incremental_spend * EMPLOYMENT_PER_CRORE_SPEND,
    }
