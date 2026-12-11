"""
Energy domain: solar_expansion, wind_energy, battery_storage (see
their `simulation_module: "energy"` tag in
app/climate_knowledge/interventions_data.py).

Autonomous drift (demo assumption, no source_reference): electricity
demand grows ~2%/year from population/economic growth, and CO2 drifts
up slightly on a business-as-usual basis tied to that demand growth —
both independent of any policy, representing what happens if nothing
is done.
"""
from typing import Any, Dict, List

from app.simulation_v2.state import module_intervention_effects

MODULE_NAME = "energy"


def autonomous_drift(state: Dict[str, float], year_index: int) -> Dict[str, float]:
    energy_demand = state.get("energy_demand", 0.0)
    co2 = state.get("co2_mt", 0.0)
    return {
        "energy_demand": energy_demand * 0.02,
        "co2_mt": co2 * 0.01,
    }


def intervention_effects(
    allocations: List[Dict[str, Any]], delta_fraction: float
) -> Dict[str, float]:
    return module_intervention_effects(MODULE_NAME, allocations, delta_fraction)
