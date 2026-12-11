# ClimateVerse — Assumptions & Model Limitations

**ClimateVerse is a decision-support prototype using simplified models
and configured assumptions. Results are projections under those
assumptions, not guaranteed real-world forecasts.**

This is the single consolidated statement of what's real data and
what's a modeling assumption, referenced from the frontend's
"Assumptions & Model Limitations" section and every generated report
(`GET /api/policies/v2/{id}/report`).

## What's synthetic

- **The baseline city** (Pune, India) is real in name only — its
  population, area, and every starting indicator value
  (`app/climate_knowledge/baseline.py`) are synthetic, Pune-inspired
  demo figures, not measured real-world data.
- **Every intervention's cost-per-unit and impact coefficients**
  (`app/climate_knowledge/interventions_data.py`) are marked
  `source_type: "model_assumption"` — reasonable-order-of-magnitude
  placeholders for a decision-support prototype, not sourced from a
  specific study, government dataset, or vendor quote. `source_reference`
  is empty for all of them; if real sourced data is configured later,
  it will populate that field and this document should be updated to
  say so per-parameter rather than as a blanket disclaimer.
- **Autonomous background drift** in `app/simulation_v2/` (population
  growth increasing demand/waste, a mild warming trend, slowly
  declining biodiversity absent protection, etc.) — small, deliberately
  conservative "what happens if nothing is done" trends, not a climate
  model.
- **The linear ramp** by which a policy's intervention quantity phases
  in from year 0 to its deadline — real deployments rarely ramp
  perfectly linearly, but this is a defensible simplification absent
  a specific deployment schedule.
- **Economic effects** (`app/simulation_v2/economy.py`) are a generic
  "spend → GDP/employment bump" placeholder, since the Intervention
  registry doesn't yet model economic impact per intervention
  individually.

## What's a genuine calculation (not a guess), given the above inputs

- Every **cost figure** shown (`total_cost_crore`, per-allocation
  `cost_crore`) is `quantity × cost_per_unit_crore` — arithmetic on the
  assumption above, not a separate guess.
- Every **baseline/projected/target_status** value
  (`app/impact_engine_v2.py`) is read directly off a real simulated
  timeline — the simulation's *inputs* are assumptions, but the
  reported numbers are that simulation's actual output, not invented
  on top of it.
- `required_budget_estimate_crore` is explicitly labeled a "rough
  linear estimate" — it extrapolates from the achieved-progress-per-
  rupee-spent rate already observed, which itself may not scale
  linearly forever (diminishing returns, supply constraints, etc. are
  not modeled).
- Every **Impact/Trade-off Engine figure** and every **agent's stated
  metric** traces back to one of the above — never a separately
  invented number (verified in `backend/tests/test_impact_tradeoff_v2.py`
  and `test_agents_v2.py`).

## Known simplifications

- No interaction effects between simultaneously-deployed interventions
  are modeled (e.g. EV adoption reducing the marginal benefit of
  public transport expansion) — effects are summed independently.
- No geographic/spatial modeling — a policy's effect is a single
  city-wide number, not distributed across neighborhoods/districts.
- No stochastic/uncertainty modeling — every projection is a single
  point estimate, not a range or confidence interval, beyond the
  agents' own qualitative `confidence` scores (which are themselves a
  simple average of domain-agent confidence, not a statistical
  measure).
- The Social Agent's "capacity utilization" heuristic
  (`app/agents_v2.py`) is a proxy for implementation complexity, not
  real citizen-acceptance or accessibility data, which doesn't exist
  in this system.

## Where this is enforced in code, not just documented

- Every `InterventionImpact` and `ModelAssumption` DB row carries its
  own `source_type` field (`app/models.py`) — this isn't just prose,
  it's queryable per-parameter.
- `app/climate_knowledge/interventions_data.py`'s `_impact()` helper
  defaults `source_type` to `"model_assumption"` and requires an
  explicit description — there's no code path that produces an
  undocumented coefficient.
