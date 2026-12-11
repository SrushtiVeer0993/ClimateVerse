"""
Modular year-by-year Simulation Engine (Phase 7).

Combines every domain module's AUTONOMOUS background drift (population/
economic trends that continue regardless of policy — small, clearly
labeled demo assumptions, see each module's docstring) with the RAMPED
effect of a policy's intervention allocations into one YearState per
year, starting from the climate-knowledge baseline (year 0).

A policy's allocation `quantity` is its full BUILT-OUT end state (e.g.
"15,000 hectares protected"), not something deployed instantly — it
phases in linearly from year 0 to the deadline year (or the end of the
simulation window if no deadline is given). See
app/simulation/state.py:ramp_fraction.

This is the year-by-year counterpart to app/policy_engine_v2.py's
single-step `project_indicator_changes` (used for fast candidate
comparison during generation) — same registry, same coefficients, same
output value shape, just spread across a real timeline with autonomous
drift included. A later phase can swap policy_engine_v2 to call this
for its final "projected" figure instead of the single-step estimate,
without changing what either function returns.
"""
from typing import Any, Dict, List, Optional

from app.simulation_v2 import (
    energy,
    transport,
    forestry,
    water,
    biodiversity,
    urban_heat,
    waste,
    disasters,
    economy,
)
from app.simulation_v2.baseline import initial_state
from app.simulation_v2.state import ramp_fraction, apply_deltas

DOMAIN_MODULES = [
    energy,
    transport,
    forestry,
    water,
    biodiversity,
    urban_heat,
    waste,
    disasters,
    economy,
]

DEFAULT_NUM_YEARS = 10
DEFAULT_START_YEAR = 2025


def run_simulation(
    allocations: List[Dict[str, Any]],
    start_year: int = DEFAULT_START_YEAR,
    num_years: int = DEFAULT_NUM_YEARS,
    deadline: Optional[int] = None,
    baseline_overrides: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    """
    allocations: [{"intervention_id": str, "quantity": float,
                    "cost_crore": float, ...}] — the same shape
    app/policy_engine_v2.py's determine_feasible_quantity() produces,
    so a candidate policy's `allocations` list can be passed straight
    in.

    Returns a list of YearState dicts (one per year, year 0 = baseline
    through year `num_years`), each `{"year": int, <indicator_id>: float, ...}`.
    """
    num_years = max(1, num_years)
    deadline_index = (deadline - start_year) if deadline else num_years
    deadline_index = max(1, min(deadline_index, num_years))

    state = initial_state()
    state.update({key: float(value) for key, value in (baseline_overrides or {}).items() if value is not None})
    timeline = [{"year": start_year, **state}]

    for year_index in range(1, num_years + 1):
        prev_fraction = ramp_fraction(year_index - 1, deadline_index)
        curr_fraction = ramp_fraction(year_index, deadline_index)
        delta_fraction = curr_fraction - prev_fraction

        deltas: Dict[str, float] = {}

        for module in DOMAIN_MODULES:
            for indicator_id, value in module.autonomous_drift(state, year_index).items():
                deltas[indicator_id] = deltas.get(indicator_id, 0.0) + value
            for indicator_id, value in module.intervention_effects(
                allocations, delta_fraction
            ).items():
                deltas[indicator_id] = deltas.get(indicator_id, 0.0) + value

        state = apply_deltas(state, deltas)
        timeline.append({"year": start_year + year_index, **state})

    return timeline


def run_policy_simulation(
    allocations: List[Dict[str, Any]],
    start_year: int = DEFAULT_START_YEAR,
    num_years: int = DEFAULT_NUM_YEARS,
    deadline: Optional[int] = None,
    baseline_overrides: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Convenience wrapper: {"timeline": [...], "baseline": {...}, "final_state": {...}}."""
    timeline = run_simulation(allocations, start_year, num_years, deadline, baseline_overrides)
    return {
        "timeline": timeline,
        "baseline": timeline[0],
        "final_state": timeline[-1],
    }
