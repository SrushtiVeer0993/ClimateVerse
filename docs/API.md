# ClimateVerse — API Reference

All endpoints below were pulled directly from the running app's route
table, so this list is accurate as of this refactor. Legacy endpoints
are listed for completeness but not detailed further — see the
existing routers (`routers/scenarios.py`, `routers/policies.py`,
`routers/simulation.py`, `routers/agents.py`, `routers/misc.py`) for
their behavior, which this refactor did not change.

## Climate knowledge registry (Phase 1–2)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/domains` | List all 12 climate domains, each with its derived indicator/intervention lists |
| GET | `/api/indicators` | List all 19 indicators (`?domain=` to filter) |
| GET | `/api/interventions` | List all 20 interventions with units, cost, impacts (`?domain=` to filter) |
| GET | `/api/interventions/{id}` | One intervention's full detail |

## Copilot (Phase 3, 4)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/copilot/analyze` | `{message, city?}` → legacy fields + new `structured_requirement` |

**Conversation.** `POST /api/copilot/analyze` accepts an optional `context` — the
`structured_requirement` returned by the previous reply — and merges the new
message into it (values stated now win, everything else is kept, named
interventions accumulate, a new domain resets them). It returns, in addition
to the legacy fields:

| Field | Meaning |
|---|---|
| `structured_requirement` | domain, goal (action / indicator / target_value / target_unit), budget, deadline, location, requested_interventions (**only those the user actually named**), constraints |
| `ready_to_build` | `true` once goal + target + budget are known |
| `needs_clarification` | `true` only when no climate goal could be identified |
| `missing_information` | plain-language list of what is still needed (target, budget, deadline) |

Only the climate goal is mandatory to build; target and budget are asked for
because without them the engine falls back to documented default assumptions;
the deadline is asked for but never blocks.

## Policy Engine (Phase 5, 6, 9) — stateless

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/policies/v2/generate` | `{requirement, num_candidates?}` → up to 8 candidate policies, or `{supported:false, reason}` |

## Simulation Engine (Phase 7) — stateless

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/simulations/v2/run` | `{allocations, start_year?, num_years?, deadline?}` → `{timeline, baseline, final_state}` |

## Impact & Trade-off Engines (Phase 8, 10) — stateless

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/impact/v2/compute` | `{timeline, allocations, target_indicator?, target_value?, target_unit?, current_budget?}` → target impact + co-benefits |
| POST | `/api/tradeoffs/v2/analyze` | `{candidate, impact}` → benefits/costs/risks/trade-offs |

## Multi-agent analysis (Phase 11) — stateless + persisted

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/agents/v2/analyze` | `{candidate, timeline, topic?, impact?, tradeoffs?}` → domain agents + synthesis + debate messages |
| POST | `/api/agents/v2/{policy_id}/analyze` | Runs analysis for a **persisted** policy's latest simulation and **saves** it through the existing `AgentOutput`/`Debate`/`DebateMessage` tables |

## Persisted resources (Phase 12, 13)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/scenarios/v2` | `{requirement, name?}` → persist a `structured_requirement` as a Scenario |
| GET | `/api/scenarios/v2/{id}` | Fetch a persisted scenario |
| POST | `/api/scenarios/v2/{id}/policies/generate` | Generate candidates for a persisted scenario (still stateless — nothing saved yet) |
| POST | `/api/scenarios/v2/{id}/policies` | `{candidate}` → persist ONE chosen candidate as a Policy + allocations |
| POST | `/api/scenarios/v2/{id}/policies/generate-and-save` | **The policy-generation call the Policy Designer uses**: `?num_candidates=8` → generates candidates with Policy Engine V2, persists every one as a `Policy` row (replacing any earlier v2 set for that scenario) and returns `{supported, count, note?}`. `note` explains when fewer than 6 genuinely distinct policies were possible. Read them back with the unchanged `GET /api/policies/scenario/{id}`. |
| GET | `/api/policies/v2/scenario/{scenario_id}` | List persisted policies for a scenario |
| GET | `/api/policies/v2/{id}` | Fetch a persisted policy + its allocations |
| POST | `/api/policies/v2/{id}/simulate` | `{start_year?, num_years?}` → run + persist a full timeline for this policy |
| GET | `/api/simulations/v2/{id}` | Fetch a persisted simulation run's metadata |
| GET | `/api/simulations/v2/{id}/timeline` | Fetch its persisted year-by-year timeline |
| GET | `/api/simulations/v2/{id}/impacts` | Impact Engine computed from the persisted timeline + the scenario's target |
| GET | `/api/simulations/v2/{id}/tradeoffs` | Trade-off Engine computed the same way |
| GET | `/api/policies/v2/{id}/report` | Markdown report: allocations, target achievement, co-benefits, trade-offs, and an Assumptions & Model Limitations section. Returns 400 if the policy hasn't been simulated yet. |

### Typical persisted flow

```
POST /api/copilot/analyze                          → structured_requirement
POST /api/scenarios/v2                              → scenario_id
POST /api/scenarios/v2/{id}/policies/generate       → candidates (pick one)
POST /api/scenarios/v2/{id}/policies                → policy_id
POST /api/policies/v2/{policy_id}/simulate          → simulation_run_id
GET  /api/simulations/v2/{run_id}/impacts           → target achievement + co-benefits
GET  /api/simulations/v2/{run_id}/tradeoffs         → benefits/costs/risks
POST /api/agents/v2/{policy_id}/analyze             → agent debate (persisted)
GET  /api/policies/v2/{policy_id}/report            → markdown report
```

Verified end-to-end in `backend/tests/test_v2_api.py::test_full_persistence_pipeline`.

## Legacy endpoints (unchanged by this refactor)

Auth: `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`.
Cities/digital twin: `GET /api/cities`, `GET /api/cities/{id}`, `GET /api/digital-twin/{city_id}`.
Scenarios/policies: `GET,POST /api/scenarios`, `GET /api/scenarios/{id}`, `POST /api/policies/generate`, `POST /api/policies/optimize` (legacy engine; no page calls them any more), `GET /api/policies/scenario/{id}`, `GET /api/policies/{id}`.
Simulation: `POST /api/simulation/run`, `GET /api/simulation/{id}`, `GET /api/simulation/{id}/year/{year}`.
Agents/debate: `POST /api/agents/run`, `POST /api/debate/run`, `GET /api/debate/{id}`.
Disasters/employment/economy/citizen: `GET,POST /api/disasters/*`, `POST /api/employment/analyze`, `POST /api/economy/analyze`, `POST /api/citizen/analyze`.
Reports: `POST /api/reports/generate`, `GET /api/reports/templates`, `GET /api/reports/{id}`, `GET /api/reports/{id}/download`.
Dashboard/config: `GET /api/dashboard/{scenario_id}`, `GET /api/config`.
