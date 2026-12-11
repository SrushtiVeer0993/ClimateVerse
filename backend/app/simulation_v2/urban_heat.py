"""
Urban heat domain: urban_tree_planting, cool_roofs.

Autonomous drift (demo assumption): a small background warming trend
(+0.02°C/year) and rising heat risk, representing broader climate
change independent of local policy.
"""
from typing import Any, Dict, List

from app.simulation_v2.state import module_intervention_effects

MODULE_NAME = "urban_heat"


def autonomous_drift(state: Dict[str, float], year_index: int) -> Dict[str, float]:
    return {
        "temperature_c": 0.02,
        "heat_risk": 0.3,
    }


def intervention_effects(
    allocations: List[Dict[str, Any]], delta_fraction: float
) -> Dict[str, float]:
    return module_intervention_effects(MODULE_NAME, allocations, delta_fraction)
