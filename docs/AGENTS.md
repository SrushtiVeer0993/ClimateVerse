# ClimateVerse — Multi-Agent System

## Legacy: `app/agents.py`

10 deterministic rule-based agents (climate, forest, transport,
energy, water, industry, citizen, economy, policy, disaster) reading
legacy simulation output, aggregated by a coordinator into a debate.
Untouched by this refactor.

## New: `app/agents_v2.py` (Phase 11)

Six domain agents + a Policy Synthesizer, matching the roles the
project brief names exactly:

| Agent | Reads |
|---|---|
| Climate Agent | CO2/transport-emissions/temperature trend |
| Ecology Agent | forest cover/loss, biodiversity, carbon sequestration trend |
| Water Agent | water availability, groundwater, drought risk trend |
| Disaster Agent | flood/drought/heat risk trend |
| Economic Agent | cost + GDP/employment trend |
| Social Agent | real allocation-vs-max-capacity ratio (no citizen-survey data exists, so this is a heuristic over real numbers, not an invented score) |
| Policy Synthesizer | all of the above + the policy's real Impact/Trade-off Engine output |

Every domain agent shares one trend-computation helper
(`_trend(timeline, indicator_id)`) — baseline (year 0) vs. final
simulated year — so "this is worsening" detection is the same
mechanism everywhere. **Nothing is invented**: every number an agent
reports traces back to either a simulated timeline value or the
policy's own `evaluate_policy()`/Impact Engine/Trade-off Engine
output.

The Policy Synthesizer takes optional `impact` and `tradeoffs`
arguments; when a policy has been simulated (both are available), they
become authoritative over the candidate's fast pre-simulation
estimate — see `docs/AGENTS_V2.md`.

Persistence needed **no new tables**: a persisted `Policy` row (Phase
12) is a real row in the same `policies` table the existing
`AgentOutput`/`Debate`/`DebateMessage` tables already reference.

Full detail (why cross-domain "worsening" for an unrelated domain is
expected, not a bug): **`docs/AGENTS_V2.md`**.

## API

`POST /api/agents/v2/analyze` (stateless) and
`POST /api/agents/v2/{policy_id}/analyze` (persisted — runs AND saves
through the existing agent tables) — see `docs/API.md`.
