"""
Sustainable transport domain: ev_adoption, public_transport,
metro_expansion.

Autonomous drift (demo assumption): transport emissions grow ~1.5%/
year from rising vehicle ownership/traffic, absent intervention.
"""
from typing import Any, Dict, List

from app.simulation_v2.state import module_intervention_effects

MODULE_NAME = "transport"


def autonomous_drift(state: Dict[str, float], year_index: int) -> Dict[str, float]:
    transport_emissions = state.get("transport_emissions", 0.0)
    return {"transport_emissions": transport_emissions * 0.015}


def intervention_effects(
    allocations: List[Dict[str, Any]], delta_fraction: float
) -> Dict[str, float]:
    return module_intervention_effects(MODULE_NAME, allocations, delta_fraction)
