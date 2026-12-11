# ClimateVerse — Architecture

## One user-facing flow, one authoritative pipeline

The application has a single user-facing workflow:

```
AI Copilot  ->  [Build Policy]  ->  Policy Designer  ->  Simulation  ->  Trade-off (Debate)
```

Every step of that flow is backed by the registry-based pipeline
described below (Policy Engine V2, Simulation V2, Impact Engine V2,
Trade-off Engine, agents V2). There is no separate "Climate Planner"
page and no Scenario Builder: the Copilot's requirement extraction
feeds the Policy Designer directly, and the only "scenario" involved
is an internal id (kept in the frontend store, never shown to the user)
that ties a requirement to the policies generated for it.

Older code that predates this pipeline is still present where something
else depends on it — it is NOT a second way of generating policies:

| Legacy piece | Why it's still there |
|---|---|
| `app/policy_engine.py` (0-100 intensity, `POLICY_TEMPLATES`) | `seed.py` uses it to build the demo dataset; legacy `POST /api/policies/generate` / `optimize` endpoints remain callable but no page in the app calls them any more |
| `app/simulation.py`, `app/impact_engine.py`, `app/agents.py` | Used by `seed.py`, Economy/Employment/Citizen pages, and the debate flow for pre-existing (legacy-source) policies. Debate dispatches on `policy.source`: `"v2"` policies run through Simulation V2 / agents V2; a pre-existing legacy policy still runs through the old engine. |
| Legacy columns on `Policy` (`co2_reduction_pct`, `jobs_created`, ...) | Read by `/comparison`, the Digital Twin (`interventions` dict) and `_policy_out`. For v2 policies they are filled by a **bridge** (see below). |

## Legacy-compatibility bridge

Some pre-existing pages (Comparison, the 3D Digital Twin) read fixed
`Policy` columns rather than the richer v2 data. Rather than rewrite
those pages, `app/persistence_v2.py:compute_legacy_bridge_fields()`
writes best-effort values into those columns whenever a v2 policy is
persisted:

- `interventions` (0-100 dict for the Digital Twin) - derived from real
  allocations via `NEW_TO_OLD_INTERVENTION`; new interventions with no
  legacy analog (forest protection, flood management, ...) are omitted.
- `co2_reduction_pct`, `aqi_impact`, `water_impact_pct`, `gdp_impact_pct`,
  `renewable_pct`, `green_cover_pct`, `disaster_resilience` - read off the
  candidate's own projected impacts (not invented).
- `jobs_created`, `roi_pct`, `citizen_acceptance`,
  `implementation_difficulty`, `score` - **order-of-magnitude
  heuristics** (there is no v2 equivalent); they exist only so the legacy
  Comparison page has something to display and should not be treated as
  modeled results.

The accurate numbers live in `Policy.candidate_snapshot`,
`PolicyInterventionV2`, and the v2 simulation/impact/trade-off output,
which the debate flow reads when preparing its analysis.

## New-system pipeline

```
message
  │
  ▼
app/copilot.py : analyze_message()
  → Gemini (if configured) or deterministic keyword fallback
  → structured_requirement  (domain, goal, budget, requested_interventions, ...)
  │
  ▼
app/policy_engine_v2.py : generate_candidate_policies()
  → validate_requirement()          domain/indicator/intervention checks
  → determine_feasible_quantity()   BUDGET → COST MODEL → QUANTITY
  → project_indicator_changes()     fast single-step estimate (for ranking only)
  → up to 8 diverse candidate policies, transparently ranked by a weighted score
  │
  ▼  (person picks one candidate)
app/simulation_v2/engine.py : run_simulation()
  → year-by-year timeline: ramped intervention build-out + per-domain autonomous drift
  │
  ▼
app/impact_engine_v2.py : compute_full_impact()
  → REAL baseline-vs-projected for the target indicator AND every co-benefit
  │
  ▼
app/tradeoff_engine.py : analyze_tradeoffs()
  → benefits / costs / risks / trade-offs — negative impacts never hidden
  │
  ▼
app/agents_v2.py : run_agent_debate()
  → 6 domain agents (Climate, Ecology, Water, Disaster, Economic, Social)
    + Policy Synthesizer, all reading only real computed numbers
  │
  ▼
app/persistence_v2.py  (only when explicitly saved)
  → Scenario / Policy / PolicyInterventionV2 / SimulationRun /
    SimulationYearV2 / AgentOutput / Debate / DebateMessage rows
```

The user-facing flow drives these stages through the persisted,
resource-oriented endpoints (see `docs/API.md`): Copilot
`POST /api/copilot/analyze` → **Build Policy** `POST /api/scenarios/v2`
(internal id only, never shown) → Policy Designer
`POST /api/scenarios/v2/{id}/policies/generate-and-save` → select →
`/debate` (which runs the required internal simulation and impact analysis) →
`POST /api/agents/v2/{id}/analyze` (Trade-off Engine + agents).

## Where each phase's detail lives

| Phase | Topic | Doc |
|---|---|---|
| 1–3 | Domain/indicator/intervention registries, Copilot schema | `docs/INTERVENTIONS.md`, `docs/POLICY_ENGINE_V2.md` |
| 4 | Requirement validation | `docs/POLICY_ENGINE_V2.md` ("Unsupported interventions") |
| 5–6 | Policy Engine, cost model | `docs/POLICY_ENGINE_V2.md` |
| 7 | Modular simulation engine | `docs/SIMULATION_V2.md` |
| 8 | Multi-domain Impact Engine | `docs/IMPACT_ENGINE_V2.md` |
| 9 | Target achievement | `docs/POLICY_ENGINE_V2.md` / `docs/IMPACT_ENGINE_V2.md` ("Target Achievement") |
| 10 | Trade-off Engine | `docs/TRADEOFF_ENGINE_V2.md` |
| 11 | Multi-agent integration | `docs/AGENTS_V2.md` |
| 12 | Database persistence | `docs/DATA_MODEL.md` |
| 13 | API | `docs/API.md` |
| 14 | Frontend | `copilot`, `policy-designer`, `debate` pages (integrated flow); standalone Future Outlook page removed |
| 15 | Tests | `backend/tests/test_*_v2.py`, `test_climate_knowledge.py`, `test_copilot_v2.py` |
| 16 | Documentation | this file and everything it links to |

## What's still legacy-only

- Auth, the city digital twin, disaster/employment/economic/citizen
  impact seed data - untouched.
- `/comparison` still reads the legacy `Policy` columns (populated by
  the bridge above for v2 policies) rather than the v2 impact output.
- Report generation (`app/report_engine.py`) is legacy-only;
  `GET /api/policies/v2/{id}/report` is a separate, smaller markdown
  generator for the new schema (see `docs/API.md`).
