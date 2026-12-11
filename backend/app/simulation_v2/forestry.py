"""
Forestry domain: forest_protection, reforestation, forest_fire_prevention.

Autonomous drift (demo assumption): absent protection, forest cover
and biodiversity drift slightly downward each year (ongoing
degradation pressure); forest_loss_ha itself is treated as a baseline
rate the interventions reduce (see their registry coefficients), not
something that autonomously worsens further on its own.
"""
from typing import Any, Dict, List

from app.simulation_v2.state import module_intervention_effects

MODULE_NAME = "forestry"


def autonomous_drift(state: Dict[str, float], year_index: int) -> Dict[str, float]:
    return {
        "forest_cover_pct": -0.05,
        "biodiversity_index": -0.1,
    }


def intervention_effects(
    allocations: List[Dict[str, Any]], delta_fraction: float
) -> Dict[str, float]:
    return module_intervention_effects(MODULE_NAME, allocations, delta_fraction)
