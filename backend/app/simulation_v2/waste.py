"""
Waste management domain: waste_segregation, recycling.

Autonomous drift (demo assumption): unmanaged waste grows ~2%/year
from population growth, absent intervention.
"""
from typing import Any, Dict, List

from app.simulation_v2.state import module_intervention_effects

MODULE_NAME = "waste"


def autonomous_drift(state: Dict[str, float], year_index: int) -> Dict[str, float]:
    waste_tonnes = state.get("waste_tonnes", 0.0)
    return {"waste_tonnes": waste_tonnes * 0.02}


def intervention_effects(
    allocations: List[Dict[str, Any]], delta_fraction: float
) -> Dict[str, float]:
    return module_intervention_effects(MODULE_NAME, allocations, delta_fraction)
