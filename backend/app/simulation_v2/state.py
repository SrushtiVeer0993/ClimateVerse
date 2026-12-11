"""
Shared YearState mechanics used by every domain module
(energy.py, forestry.py, water.py, ...):

- ramp_fraction(): an intervention's full `quantity` is its built-out
  END STATE, not something deployed instantly in year 1. It phases in
  linearly from year 0 to its deadline year (or the end of the
  simulation window if no deadline is given). ramp_fraction() gives
  the cumulative fraction built by a given year index; engine.py takes
  the difference between consecutive years to get "how much got built
  THIS year" and applies only that slice's effect.

- module_intervention_effects(): every domain module's intervention
  handling is identical in shape (find this module's interventions
  among the policy's allocations, apply their registry-declared
  coefficients to the incremental quantity ramped in this year) — so
  it's implemented once here instead of once per module.

- apply_deltas(): applies a year's accumulated indicator deltas to the
  running state, with the same non-negative / 0-100%-for-percentages
  clamping used in app/policy_engine_v2.py's projection, so a full
  simulation and the lightweight single-step projection never disagree
  about what a "valid" indicator value looks like.
"""
from typing import Any, Dict, List

from app.climate_knowledge import INTERVENTION_REGISTRY, INDICATOR_REGISTRY


def ramp_fraction(year_index: int, deadline_index: int) -> float:
    deadline_index = max(1, deadline_index)
    return max(0.0, min(1.0, year_index / deadline_index))


def module_intervention_ids(module_name: str) -> List[str]:
    return [
        i_id
        for i_id, definition in INTERVENTION_REGISTRY.items()
        if definition["simulation_module"] == module_name
    ]


def module_intervention_effects(
    module_name: str,
    allocations: List[Dict[str, Any]],
    delta_fraction: float,
) -> Dict[str, float]:
    """
    Incremental (this-year-only) indicator deltas contributed by the
    interventions belonging to `module_name`, for the slice of their
    full allocated quantity that ramped in during this year.
    """
    ids = set(module_intervention_ids(module_name))
    deltas: Dict[str, float] = {}

    for alloc in allocations:
        if alloc.get("intervention_id") not in ids:
            continue
        definition = INTERVENTION_REGISTRY[alloc["intervention_id"]]
        incremental_quantity = alloc["quantity"] * delta_fraction
        for impact in definition["impacts"]:
            sign = 1.0 if impact["effect_type"] == "increases" else -1.0
            deltas[impact["indicator"]] = (
                deltas.get(impact["indicator"], 0.0)
                + sign * impact["coefficient"] * incremental_quantity
            )
    return deltas


def apply_deltas(state: Dict[str, float], deltas: Dict[str, float]) -> Dict[str, float]:
    new_state = dict(state)
    for indicator_id, delta in deltas.items():
        indicator_def = INDICATOR_REGISTRY.get(indicator_id)
        if not indicator_def:
            continue
        value = new_state.get(indicator_id, 0.0) + delta
        if indicator_def["unit"] == "%":
            value = max(0.0, min(100.0, value))
        else:
            value = max(0.0, value)
        new_state[indicator_id] = round(value, 4)
    return new_state
