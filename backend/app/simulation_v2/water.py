"""
Water security domain: rainwater_harvesting, wastewater_recycling,
smart_irrigation.

Autonomous drift (demo assumption): water availability and groundwater
drift slightly downward each year from rising demand, absent
intervention.
"""
from typing import Any, Dict, List

from app.simulation_v2.state import module_intervention_effects

MODULE_NAME = "water"


def autonomous_drift(state: Dict[str, float], year_index: int) -> Dict[str, float]:
    return {
        "water_availability_pct": -0.3,
        "groundwater_level": -0.2,
    }


def intervention_effects(
    allocations: List[Dict[str, Any]], delta_fraction: float
) -> Dict[str, float]:
    return module_intervention_effects(MODULE_NAME, allocations, delta_fraction)
