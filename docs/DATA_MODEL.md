# ClimateVerse — Data Model

Covers the tables added or extended for the new pipeline (Phase 12).
Every change is additive — new nullable columns, new child tables —
nothing was removed or renamed, so every legacy row and query keeps
working. See `backend/app/models.py` for the authoritative SQLAlchemy
definitions.

## New climate-knowledge tables (Phase 1–2)

Seeded idempotently from `app/climate_knowledge/*.py` on every startup
(`app/climate_knowledge/seed.py`) — the Python modules are the source
of truth, these tables are a queryable mirror.

- **`ClimateDomain`** (`climate_domains`) — `id` (slug, e.g. `"forestry"`), `name`, `description`, `indicators` (JSON list, derived), `interventions` (JSON list, derived).
- **`Indicator`** (`indicators`) — `id`, `name`, `unit`, `description`, `direction`, `domain` (FK).
- **`Intervention`** (`interventions`) — `id`, `name`, `domain_id` (FK), `description`, `implementation_unit`, `min_quantity`, `max_quantity`, `enabled`, `aliases` (JSON), `simulation_module`, `assumption_metadata` (JSON: cost per unit + source type).
- **`InterventionImpact`** (`intervention_impacts`) — one row per (intervention, indicator) effect: `effect_type`, `coefficient`, `coefficient_unit`, `model_version`, `source_type`, `assumption_description`, `is_primary_effect`.
- **`ModelAssumption`** (`model_assumptions`) — standalone documented parameters (currently: each intervention's `cost_per_unit_crore`).

## Extended existing tables (Phase 12)

### `Scenario` (`scenarios`)
Pre-existing columns unchanged. New, all nullable:

| Column | Type | Meaning |
|---|---|---|
| `source` | String, default `"legacy"` | `"v2"` for new-pipeline scenarios |
| `domain` | String | e.g. `"forestry"` |
| `target_indicator` | String | e.g. `"forest_loss_ha"` |
| `target_value` | Float | e.g. `30` |
| `target_unit` | String | `"percent"` \| `"absolute"` |
| `deadline` | Integer | target year |
| `requested_interventions` | JSON list | intervention ids the user named |
| `unsupported_requests` | JSON list | raw names that didn't resolve |
| `structured_requirement` | JSON | the full Copilot output, verbatim |

`city_id` is still a required FK (shared with the legacy system) —
`app/persistence_v2.py:_resolve_city_id` matches the requirement's
`location` text to an existing city, falling back to the demo Pune
city, so new-pipeline scenarios don't need their own city concept.

### `Policy` (`policies`)
Pre-existing columns unchanged. New, all nullable:

| Column | Type | Meaning |
|---|---|---|
| `source` | String, default `"legacy"` | `"v2"` marker |
| `strategy` | String | e.g. `"low_cost"`, `"target_focused"` |
| `feasible` | Boolean | from the candidate at generation time |
| `candidate_snapshot` | JSON | the full `policy_engine_v2` candidate dict, verbatim |

A v2 `Policy` row is a REAL row in the same `policies` table the
legacy system and the existing `AgentOutput`/`Debate` tables already
reference — which is why Phase 11's agent persistence needed no
further schema changes (see `docs/AGENTS_V2.md`).

### `SimulationRun` (`simulation_runs`)
Pre-existing columns unchanged. New, all nullable: `source`,
`start_year`, `num_years`, `deadline`.

## New child tables (Phase 12)

- **`PolicyInterventionV2`** (`policy_interventions_v2`) — one row per intervention in a persisted v2 policy: `policy_id` (FK), `intervention_id` (FK to the new `Intervention` table), `quantity`, `unit`, `cost_crore`. The spec's "normalized PolicyIntervention table."

- **`SimulationYearV2`** (`simulation_years_v2`) — one row per simulated year for a v2 `SimulationRun`: `simulation_run_id` (FK), `year`, `state` (JSON — the full `{indicator_id: value}` dict for that year). Unlike the legacy `SimulationYear` (fixed columns for the old ~14 indicators), this is schema-free across all 19 new indicators, so the indicator registry can grow without a migration.

## Reused as-is (no schema change needed)

- **`AgentOutput`**, **`Debate`**, **`DebateMessage`** — `app/persistence_v2.py:persist_agent_debate()` writes v2 agent analysis through these directly, since `policy_id` already points at a real row.
- **`City`**, **`User`**, **`DataSource`** — used by `_resolve_city_id` and auth, unchanged.

## Entity relationships (new tables only)

```
Scenario (source="v2")
  │ 1─┬─* Policy (source="v2")
  │   │    │ 1─*  PolicyInterventionV2 ──* Intervention
  │   │    │ 1─*  SimulationRun (source="v2")
  │   │    │        │ 1─*  SimulationYearV2
  │   │    │ 1─*  AgentOutput
  │   │    │ 1─*  Debate ──1─* DebateMessage
```

## Migration strategy actually used

SQLite, demo-data project — `Base.metadata.create_all(bind=engine)` is
additive and non-destructive, called on every startup (both the
legacy `seed()` and `seed_climate_knowledge()`). New columns are
nullable so existing rows are valid without a backfill. No Alembic
migration tooling was introduced; if ClimateVerse moves to Postgres or
needs real migrations later, these SQLAlchemy models are the source of
truth to generate them from.
