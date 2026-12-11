"""
Biodiversity domain: habitat_restoration, protected_areas.

Autonomous drift (demo assumption): biodiversity index drifts slightly
downward each year from ongoing habitat pressure (urbanization,
fragmentation), absent intervention. Note this stacks with forestry.py's
own small biodiversity drift — both forest health and dedicated habitat
protection contribute to overall biodiversity in this simplified model.
"""
from typing import Any, Dict, List

from app.simulation_v2.state import module_intervention_effects

MODULE_NAME = "biodiversity"


def autonomous_drift(state: Dict[str, float], year_index: int) -> Dict[str, float]:
    return {"biodiversity_index": -0.2}


def intervention_effects(
    allocations: List[Dict[str, Any]], delta_fraction: float
) -> Dict[str, float]:
    return module_intervention_effects(MODULE_NAME, allocations, delta_fraction)
