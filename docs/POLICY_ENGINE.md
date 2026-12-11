# ClimateVerse — Policy Engine

## Legacy: `app/policy_engine.py`

`INTERVENTION_PROFILES` (17 entries, 0–100 abstract "intensity", not
real units) combined via `allocate_intervention_intensities()`
(budget/target → intensity directly) into one of 10 hardcoded
`POLICY_TEMPLATES`, scored by a single hidden weighted formula
(`score_policy()`). Untouched by this refactor — still what the
legacy Scenario/Policy frontend pages call.

## New: `app/policy_engine_v2.py` (Phase 5, 6, 9)

Dynamically builds candidate policies from the Intervention registry
— never a fixed template catalogue, never an abstract intensity scale.

```
generate_candidate_policies(structured_requirement)
  → validate_requirement()            domain/indicator/intervention checks,
                                       including cross-cutting indicators
                                       like co2_mt whose own domain has no
                                       interventions
  → _build_strategy_pools()           5-8 distinct strategies: user-
                                       requested, target-focused, low-cost,
                                       balanced, co-benefit-focused, and a
                                       diversity floor of single-intervention
                                       options
  → for each strategy:
      determine_feasible_quantity()   BUDGET → COST MODEL → QUANTITY,
                                       capped at real max capacity
      project_indicator_changes()     fast single-step impact estimate
      evaluate_target_status()        baseline vs projected vs target,
                                       + required_budget_estimate_crore
      validate_policy()               quantity-bounds sanity check
      evaluate_policy()               exposed dimensions — feasibility,
                                       cost, target achievement, co-benefit
                                       count — NEVER one hidden score
```

An unsupported requested intervention is reported as
`{"supported": false, "reason": "..."}`, never silently substituted
with the domain's full intervention set (spec section 10, test 6).

The fast `project_indicator_changes()` estimate here is superseded by
the real, simulation-based `app/impact_engine_v2.py` once a candidate
is chosen — see `docs/POLICY_ENGINE_V2.md` for a concrete case where
they disagreed.

Full detail (cost-model formula, strategy definitions, cross-cutting
indicator handling): **`docs/POLICY_ENGINE_V2.md`**.

## API

`POST /api/policies/v2/generate` (stateless) and
`POST /api/scenarios/v2/{id}/policies/generate` +
`POST /api/scenarios/v2/{id}/policies` (persisted) — see `docs/API.md`.
