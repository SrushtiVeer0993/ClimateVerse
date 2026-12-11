# ClimateVerse — Simulation

ClimateVerse has two simulation engines, running side by side.

## Legacy: `app/simulation.py`

A single function, `run_full_simulation()`, computing ~14 hardcoded
CO2-centric indicators (CO2, AQI, water, green cover, renewables,
temperature, GDP, employment, EV adoption, biodiversity, SDG score)
year-by-year from 0–100 intervention intensities. Still used by the
legacy Scenario/Policy pages, `agents.py`, `impact_engine.py`, and
`seed.py`. Untouched by this refactor. See `docs/FORMULAS.md` for its
formulas.

## New: `app/simulation_v2/` (Phase 7)

A modular package — one file per climate domain (`energy.py`,
`transport.py`, `forestry.py`, `water.py`, `urban_heat.py`, `waste.py`,
`biodiversity.py`, `disasters.py`, `economy.py`), orchestrated by
`engine.py`, covering all 19 new registry indicators. Key differences
from the legacy engine:

- **Real-world quantities, ramped in over time** — a policy's
  `quantity` (e.g. "2,000 hectares protected") is its end state,
  phased in linearly from year 0 to the deadline year, not deployed
  instantly.
- **Per-domain autonomous drift** — each module declares its own small
  "what happens if nothing is done" background trend, instead of one
  monolithic formula.
- **Shared mechanics, not copy-pasted per module** — every domain
  module's intervention-effect handling is one line
  (`module_intervention_effects(...)` in `state.py`), driven entirely
  by the Intervention registry's `simulation_module` tag and impact
  coefficients — adding a 21st intervention needs no changes here.

Full detail, including the exact ramping formula and every module's
autonomous-drift assumption: **`docs/SIMULATION_V2.md`**.

## API

- Legacy: `GET /api/scenarios/{id}` → triggers a legacy simulation
  indirectly via the Scenario/Policy flow (see `routers/simulation.py`).
- New: `POST /api/simulations/v2/run` (stateless, given allocations
  directly) and `POST /api/policies/v2/{id}/simulate` (persisted, for
  a saved policy) — see `docs/API.md`.
