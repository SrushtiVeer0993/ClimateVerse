# ClimateVerse — Modular Simulation Engine v2 (Phase 7)

> **Disclaimer**: same as `FORMULAS.md` / `POLICY_ENGINE_V2.md` — every
> coefficient here is a documented `model_assumption`, not measured
> real-world data. The old `app/simulation.py` (single-file, CO2-
> centric, 0–100 intensity) is untouched and still powers the existing
> Scenario/Policy frontend pages; this is the new, parallel, registry-
> based engine, package-named `simulation_v2` specifically to avoid a
> module/package naming collision with it.

## Layout

```
backend/app/simulation_v2/
    __init__.py     re-exports run_simulation, run_policy_simulation
    engine.py       orchestrates every domain module, year by year
    baseline.py     initial_state() — year 0 from climate_knowledge.BASELINE
    state.py        ramp_fraction(), module_intervention_effects(), apply_deltas()
    energy.py       solar_expansion, wind_energy, battery_storage
    transport.py    ev_adoption, public_transport, metro_expansion
    forestry.py     forest_protection, reforestation, forest_fire_prevention
    water.py        rainwater_harvesting, wastewater_recycling, smart_irrigation
    urban_heat.py   urban_tree_planting, cool_roofs
    waste.py        waste_segregation, recycling
    biodiversity.py habitat_restoration, protected_areas
    disasters.py    flood_management, heat_action_plan
    economy.py      gdp_billion_usd, employment_index (cross-cutting, no
                     interventions of its own — see below)
```

Each domain module (all but `economy.py`) has the identical two-function
shape:

```python
def autonomous_drift(state, year_index) -> Dict[str, float]:
    """Small background change independent of any policy."""

def intervention_effects(allocations, delta_fraction) -> Dict[str, float]:
    """This module's share of the policy's ramped-in effect this year."""
    return module_intervention_effects(MODULE_NAME, allocations, delta_fraction)
```

`intervention_effects` is a one-line call into the shared
`state.module_intervention_effects()` — it filters `allocations` down
to the interventions tagged with this module's name (via each
intervention's `simulation_module` field in
`app/climate_knowledge/interventions_data.py`) and applies their
registry-declared coefficients. This is implemented once, not once per
module, so adding a 21st intervention to the registry needs zero
changes here — it's picked up automatically by whichever module its
`simulation_module` tag names.

`economy.py` is the one exception: no intervention is tagged
`simulation_module="economy"` (GDP/employment aren't a climate domain,
they're cross-cutting outcomes), so instead of filtering by
intervention id it computes a generic effect from the policy's total
incremental spend this year — a placeholder until the registry models
economic impact per intervention.

## How a policy's `quantity` becomes a timeline

A candidate policy's `allocations[i].quantity` (from
`app/policy_engine_v2.py`) is its **full built-out end state** — e.g.
"15,000 hectares protected" — not something deployed instantly.
`engine.run_simulation()` ramps it in **linearly** from year 0 to the
requirement's `deadline` (or the end of the simulation window if no
deadline was given):

```
ramp_fraction(year_index, deadline_index) = clamp(year_index / deadline_index, 0, 1)
```

Each year, only the *incremental* slice of quantity that ramped in
during that year (`curr_fraction - prev_fraction`) contributes its
coefficient × quantity effect — so a policy's impact builds up
realistically over the timeline instead of jumping to its full effect
in year 1.

## Autonomous drift

Every domain module also adds a small, independent-of-policy
background trend each year (population growth increasing waste/energy
demand, a mild warming trend, slowly declining biodiversity absent
protection, etc.) — see each module's docstring for its specific
assumption. These are intentionally small and are the same kind of
"what happens if nothing is done" baseline drift the old
`app/simulation.py` models, just decomposed per domain instead of in
one function.

## Relationship to `policy_engine_v2.py`

`policy_engine_v2.py`'s `project_indicator_changes()` is a **single-step**
version of the same calculation (full quantity, no ramping, no
autonomous drift) — deliberately cheap so 5–8 candidates can be
generated and compared quickly. `simulation_v2.run_simulation()` is the
**full multi-year version** for once a policy is chosen: same registry,
same coefficients, same output shape, just spread across a real
timeline. They are not yet wired together (see
`docs/POLICY_ENGINE_V2.md`, "what's not done yet") — candidate ranking
still uses the fast version.

## API

`POST /api/simulations/v2/run`

```json
{
  "allocations": [
    {"intervention_id": "forest_protection", "quantity": 2000, "cost_crore": 100}
  ],
  "start_year": 2025,
  "num_years": 10,
  "deadline": 2035
}
```

→ `{"timeline": [...one YearState per year, year 0 through num_years...],
    "baseline": {...year 0...}, "final_state": {...last year...}}`

A candidate policy's `allocations` list from
`POST /api/policies/v2/generate` can be passed to this endpoint
unmodified — verified end-to-end (Copilot → candidate → simulate).
