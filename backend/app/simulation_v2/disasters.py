"""
Disaster risk domain: flood_management, heat_action_plan.

Autonomous drift (demo assumption): flood and drought risk drift
slightly upward each year, representing broader climate-change-driven
weather volatility independent of local policy. (heat_risk's own
autonomous drift lives in urban_heat.py, since it's that module's
primary indicator.)
"""
from typing import Any, Dict, List

from app.simulation_v2.state import module_intervention_effects

MODULE_NAME = "disasters"


def autonomous_drift(state: Dict[str, float], year_index: int) -> Dict[str, float]:
    return {
        "flood_risk": 0.2,
        "drought_risk": 0.2,
    }


def intervention_effects(
    allocations: List[Dict[str, Any]], delta_fraction: float
) -> Dict[str, float]:
    return module_intervention_effects(MODULE_NAME, allocations, delta_fraction)
