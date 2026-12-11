# ClimateVerse — New Climate-Knowledge Architecture (Phases 1–3, 5–6)

> **Disclaimer**: Same as `FORMULAS.md` — this is a decision-support
> prototype. All coefficients, costs and baselines below are marked
> `model_assumption` in the code and database; none are scientifically
> validated or measured real-world figures.

This document covers the NEW architecture added alongside the original
CO2-centric system (`app/policy_engine.py`, `app/simulation.py`,
`app/impact_engine.py`, which remain untouched and still power the
existing Scenario/Policy/Simulation pages). The new system is additive
and does not yet replace the old one in the frontend — see "What's not
done yet" below.

## Why this exists

The original system treated every request as CO2 reduction, used an
abstract 0–100 "intensity" instead of real units, and picked from 10
hardcoded policy templates. This refactor generalizes ClimateVerse to
~12 climate domains and dynamically builds candidate policies from a
reusable intervention registry, per the project brief.

## Architecture

```
message
  -> app/copilot.py: analyze_message()
       -> Gemini (if configured) or deterministic keyword fallback
       -> build_structured_requirement() / _fallback_structured_requirement()
       -> structured_requirement  (domain, goal, budget, requested_interventions, ...)
  -> app/policy_engine_v2.py: generate_candidate_policies(structured_requirement)
       -> validate_requirement()          domain/indicator/intervention checks
       -> determine_feasible_quantity()   BUDGET -> COST MODEL -> QUANTITY
       -> project_indicator_changes()     lightweight linear impact projection
       -> evaluate_target_status()        baseline vs projected vs target
       -> validate_policy() / evaluate_policy()   exposed dimensions, no hidden score
  -> {"supported": true, "candidates": [...]}
```

Two new routers expose this:

- `GET /api/domains`, `/api/indicators`, `/api/interventions(/{id})`
  (`app/routers/climate_knowledge.py`) — read the registry.
- `POST /api/policies/v2/generate` — structured_requirement in, candidates out.
  (`app/routers/policy_engine_v2.py`)

## Climate knowledge registry (`app/climate_knowledge/`)

- `domains.py` — 12 domains (id, name, description only; which
  indicators/interventions belong to a domain is *derived*, never
  hand-mapped twice, from `indicators.py` / `interventions_data.py`).
- `indicators.py` — 19 indicators, each with a canonical home domain
  and a `direction` (`lower_is_better` / `higher_is_better`).
- `interventions_data.py` — 20 interventions, each with a real-world
  `implementation_unit` (MW installed, hectares protected, vehicles,
  ...), a `cost_per_unit_crore` assumption, and an `impacts` list
  (one entry per indicator it affects, `is_primary` flagging its main
  purpose vs. co-benefits/side-effects).
- `baseline.py` — one baseline value per indicator (`value`, `unit`,
  `year`, `source_type`), all synthetic/Pune-inspired demo data.
- `seed.py` — idempotently upserts all of the above into the DB tables
  in `app/models.py` (`ClimateDomain`, `Indicator`, `Intervention`,
  `InterventionImpact`, `ModelAssumption`) on every startup. The
  Python modules are the source of truth; the DB is a queryable mirror
  (per the brief: DB stores parameters/definitions, Python stores
  calculation logic).

To add a 21st intervention: add one entry to `INTERVENTION_REGISTRY` in
`interventions_data.py` (unit, cost, impacts) — nothing else to touch;
the domain listing, API, seed, Copilot vocabulary and Policy Engine all
pick it up automatically on next startup.

## Cost model (Phase 6)

`determine_feasible_quantity(intervention_id, allocated_budget_crore)`:

```
quantity = min(allocated_budget_crore / cost_per_unit_crore, max_quantity)
cost     = quantity * cost_per_unit_crore
```

If no budget is given for an intervention, it defaults to 30% of that
intervention's `max_quantity` (`DEFAULT_DEPLOYMENT_SHARE` in
`policy_engine_v2.py`) so a policy can still be generated and compared
— this is flagged in the response's `assumption` field, never silently
assumed.

## Impact projection (temporary, pre-Phase-7)

`project_indicator_changes(allocations)` sums, per indicator,
`± coefficient * quantity` across every intervention in the policy,
then adds that delta to the indicator's baseline. This is a
**deliberately simple linear, single-step** projection — not a
year-by-year simulation. It exists so candidate policies can be
compared and target achievement estimated now, ahead of the modular
`app/simulation/` package (Phase 7) and the generalized Impact Engine
(Phase 8) that will eventually replace it. The output shape
(`baseline`, `projected`, `absolute_change`, `percentage_change`,
`direction`) is already the shape those phases will use, so downstream
consumers won't need to change when the calculation method does.

## Target handling (Phase 8/9, scoped version)

`evaluate_target_status()` compares the projected change against the
user's target — it is an **objective the policy is measured against**,
never a formula that back-calculates quantity from the target (the
thing the spec explicitly forbids). If a policy's interventions don't
touch the target indicator at all, that's reported as honest zero
progress (`projected_target_not_achieved`), not as "no target set".

## Candidate diversity (Phase 5, 20–21)

`generate_candidate_policies()` never returns a fixed catalogue.
`_build_strategy_pools()` builds up to 8 distinct strategies per request
(`num_candidates`, default 8), in priority order:

- **User-Requested Mix** — exactly the interventions the user *named*
  (never goal words like "CO2"); the other strategies still draw on the
  full relevant pool as labelled alternatives.
- **Target-Focused** — the 1–2 interventions with the lowest cost per unit
  of effect **on the target indicator** (an intervention with no declared
  effect on it scores zero — it never borrows another indicator's coefficient).
- **Low-Cost** — the single most cost-efficient intervention for the target.
- **`<Domain>-Focused`** (e.g. *Renewable Energy-Focused*, *Sustainable
  Transport-Focused*) — when the pool spans several domains, the budget
  concentrated on one domain's interventions.
- **Balanced** — up to four interventions, split evenly.
- **Multi-Benefit** — the 1–2 interventions with the most secondary effects.
- **`<Intervention> Only`** — filler of last resort so a small domain still
  offers distinct options.

**Duplicate filtering.** A candidate is dropped if its intervention set is
identical to one already kept (quantities are derived from the cost model,
so "Solar 100 MW + EV 5000" and "Solar 101 MW + EV 5000" can never both
appear) **or** if it models to the same cost and indicator outcomes. Partial
overlap is deliberately *not* treated as duplication — "three water
interventions" and "those three plus forest protection" are different policies.

Fewer than 6 results is normal and honest when the registry cannot support
more (e.g. `urban_heat` has only two interventions → 3 policies); the API
returns a `note` saying so rather than padding the list.

Quantities follow the existing cost model: the budget is split evenly across
a policy's interventions, each capped at its real maximum capacity. No
optimization algorithm is applied.

## Unsupported interventions (Phase 10, test 6)

`structured_requirement.unsupported_requests` carries any raw names
Gemini (or the registry-aware fallback) recognized as *not* matching
any known intervention. If the user named only unsupported
interventions (`requested_interventions` empty *and*
`unsupported_requests` non-empty), `generate_candidate_policies()`
returns `{"supported": false, "reason": "This intervention is not
currently modeled by ClimateVerse: <names>."}` rather than silently
falling back to the domain's full intervention set.

## Cross-cutting indicators (e.g. CO2)

`carbon_emissions` deliberately has **no interventions of its own** —
CO2 is a co-benefit of solar/wind/EV/public-transport/reforestation/
recycling, whose *home* domains are elsewhere. `validate_requirement()`
therefore builds its candidate pool from `interventions_for_domain(domain)
∪ interventions_for_indicator(indicator)` (see
`interventions_for_indicator` in `interventions_data.py`), not domain
membership alone — otherwise a CO2 request would find no interventions
at all.

## What's not done yet

- The OLD `app/policy_engine.py` (0–100 intensity, `POLICY_TEMPLATES`)
  is untouched and still what the existing Scenario/Policy
  frontend pages call.
- `policy_engine_v2.py`'s candidate *ranking* (during generation, before
  a candidate is chosen) still uses the fast single-step
  `project_indicator_changes`, not a full simulation — this is
  intentional, so generating 5–8 candidates stays cheap. Once a
  candidate is chosen, `docs/SIMULATION_V2.md` → `docs/IMPACT_ENGINE_V2.md`
  → `docs/TRADEOFF_ENGINE_V2.md` take over with the real simulated
  numbers (see the integrated flow (`docs/ARCHITECTURE.md`)).
- Generated policies are **not persisted** — the whole v2 pipeline is
  stateless (Scenario/Policy DB persistence for the new schema is
  Phase 12, which needs `Scenario`/`Policy` model changes not yet made).
- The frontend does not render any of this yet (Phase 14).

## Implementation planning, target typing and feasibility (update)

- **Targets keep their type.** `goal.target_unit` is `percent` (relative change: `decrease`/`increase`) or `absolute` (a level: `below`/`above` strict, `at_most`/`at_least` inclusive). One comparator, `policy_engine_v2.compare_to_target`, serves the Policy Engine and the Impact Engine; a target whose unit the indicator cannot measure is reported as `target_unit_incompatible`, never compared.
- **Feasibility uses unrounded values.** Quantities are floored, costs are not rounded, and `FEASIBILITY_EPSILON_CRORE` (1e-9) only absorbs float noise. Round only for display.
- **Implementation plans** come from `app/implementation_planner.py`: a policy-specific registry playbook is enriched on first detail view by the configured local Ollama model, then stored in `Policy.candidate_snapshot["implementation_plan"]`. The five phases cover preparation, infrastructure setup, pilot, rollout, and monitoring. Ollama can add activities, milestones, and local-verification questions only; costs, quantities, schedules, risks, stakeholders and KPIs remain deterministic model/playbook data. Generated recommendations are not verified facts. Stakeholders are generic roles; risks carry no probabilities; phase timing is illustrative; the category cost split is illustrative. If Ollama is unavailable or its output fails validation, the relevant deterministic playbook is shown and labelled.
- `jobs_created`, `roi_pct`, `citizen_acceptance` and `score` on v2 policies are heuristic placeholders (see `persistence_v2.HEURISTIC_LEGACY_FIELDS`) and are no longer shown as predictions.


## Strategy generation, ranking and cards (update)

- **Strategies come from calculated outcomes.** `_plan_strategies` runs every action-set of up to 3 actions through the same cost/impact model, then picks: your requested mix, highest impact, cost-efficient (reaches the target for the least money, or half the budget when it cannot), one theme at a time (theme = the primary effect of each action), a balanced spread across themes, widest benefits, and the best single action. Near-duplicates (similar actions, cost and results) are dropped, so the strategies differ in actions, spend and results — not just names.
- **Ranking uses a disclosed weighted score.** Goal progress is weighted 40%, budget fit 25%, cost efficiency 20%, additional benefits 10%, and deadline feasibility 5%. Goal progress comes from the modelled primary-impact change in the requested direction; absolute target progress may exceed 100% when the projection goes beyond the target. An incompatible or unmeasurable target is shown as not modelled and receives a neutral ranking component. Budget fit is neutral when no budget was provided. Cost efficiency compares capped goal-progress percentage per estimated crore against the other generated options. Additional-benefit score is the share of modelled co-benefits that improve. No validated per-policy duration model exists, so deadline feasibility is explicitly unassessed and contributes the same neutral value to each policy. Each policy stores its score, component values, rank reason and comparisons with adjacent options, along with `card` (cost, budget status, impact level, main actions, best-suited-for, trade-off, badges) in `candidate_snapshot`.
- **Impact level** has ONE rule (`implementation_planner.rate_impact`) shared by cards and the details page.
- **Fixes:** "forest cover" now maps to the forest-cover measure (it mapped to forest loss); 0-100 index scales are clamped like percentages (biodiversity projected to 117); temperature is shown in °C, not as a percentage.
- **Known model assumption, unchanged:** urban tree planting is configured to cool the *city-wide average* by ~3 °C at full scale (registry coefficient). Results are labelled "modelled estimates"; the coefficient should be reviewed by a domain expert.
- The details page shows only the plain-language summary; technical data stays in the API and database.


## Citizen implementation plan (update)

The policy detail view leads with a plain-language objective and explanation of how the selected intervention works, then shows the model baseline, the user's target and the modelled projection as separate values. Percent targets are converted from the baseline in the requested direction (for example, reducing 210,000 tonnes/year by 30% gives a target level of 147,000 tonnes/year). Baselines and projections are labelled as model estimates, not verified city measurements or guaranteed results. Five intervention-specific delivery stages follow, with practical actions, suggested responsible roles and expected milestones. The configured local Ollama model adds concise explanations, activities, milestones and local checks; its response is cached per policy and limited to 1,000 generated tokens. Deterministic calculations remain authoritative.

The displayed delivery window is an illustrative estimate based on the selected intervention types (quick: 2 years, build: 4, grow: 5, ongoing: 3). A deadline does not compress the stages: when the estimated end date is later than the user's deadline, the page flags that schedule risk for local feasibility review. Budget totals are cost-model estimates; infrastructure, equipment, staffing, operations and monitoring allocations are illustrative, not verified prices. Progress tracking highlights a few practical measures, while resource lists, local checks, risks and assumptions remain expandable.

## Quantitative implementation plan (update)

`implementation_planner.build_quantities` answers *what / how much / where-who / when / cost / result / trade-offs* per policy. Every number is either read from the model (quantity bought by the budget, unit cost, assumed upper limit, effect assumption, baseline) or worked out from those and the timeline (share of the assumed limit, pace if spread evenly across trial and roll-out, quantity needed before a measure hits its natural limit). It never estimates what the model lacks: planting density, survival rate, park area, street length, patrol capacity, maintenance period, capacity factors, ward-level geography. Those are listed per action in `NEEDS` as the information required, and shown as "not available".

Each action is also labelled **directly improves** / **protects rather than adds** / **supports** / **helps indirectly** relative to the policy's target measure, using the model's primary and secondary effects (e.g. forest protection mainly reduces forest loss and only gets a small direct forest-cover gain).

Saturation is reported, not hidden: where the effect assumption makes a measure reach its limit with far less than the planned quantity (forest protection: 625 ha removes all 500 ha/year of baseline loss; the plan may buy thousands), the page says so and asks whether the assumption is realistic. That coefficient (0.8 ha of annual loss avoided per protected ha) should be reviewed.
