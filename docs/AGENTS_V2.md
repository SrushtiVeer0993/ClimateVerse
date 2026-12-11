# ClimateVerse — Multi-Agent Analysis v2 (Phase 11)

> Same disclaimer as the other `*_V2.md` docs: every figure here
> traces back to a real computed number (from `policy_engine_v2.py`'s
> `evaluate_policy()` or `simulation_v2`'s timeline) — agents never
> invent a number, per the project brief's explicit requirement.

## Roles

`backend/app/agents_v2.py` implements exactly the six roles + synthesizer
named in the brief, each reading only real data:

| Agent | Reads |
|---|---|
| Climate Agent | `co2_mt`, `transport_emissions`, `temperature_c` trend (baseline year 0 vs. final simulated year) |
| Ecology Agent | `forest_cover_pct`, `forest_loss_ha`, `biodiversity_index`, `carbon_sequestration` trend |
| Water Agent | `water_availability_pct`, `groundwater_level`, `drought_risk` trend |
| Disaster Agent | `flood_risk`, `drought_risk`, `heat_risk` trend |
| Economic Agent | `total_cost_crore` (from the candidate), `gdp_billion_usd`/`employment_index` trend |
| Social Agent | average `quantity / max_quantity` across the candidate's allocations (a real-data proxy for implementation scale, since no citizen-survey data exists in this system), plus any `validate_policy()` issues |
| Policy Synthesizer | all of the above, plus the candidate's own `evaluate_policy()` output (`target_achievement`, `co_benefit_indicators`, `negative_side_effect_indicators`, `feasibility`, `cost_crore`) |

Every domain agent shares one helper, `_trend(timeline, indicator_id)`,
which computes baseline-vs-final `absolute_change`/`percentage_change`/
`direction` for one indicator from a real simulated timeline — so
"risk" detection (`direction == "worsened"`) is the same mechanism
everywhere, not a per-agent judgment call.

## Why some agents report "worsened" trends for a policy that IS working

A forestry policy's `Water Agent` output can legitimately say water
availability is "worsening" even though the policy is entirely about
forests — because `simulation_v2`'s domain modules each apply their own
small **autonomous drift** (see `docs/SIMULATION_V2.md`) independent of
the policy. This is intentional and realistic: it shows what continues
to happen in domains the chosen policy doesn't address, not a flaw in
the forestry policy itself. The Policy Synthesizer's `trade_offs` field
stays focused on the policy's OWN cost/target/co-benefit trade-offs;
the full set of domain-agent risks (including unrelated background
drift) is still available in `synthesis["risks"]` for transparency.

## Statelessness (and what's needed for persistence)

`agents_v2.py`/`routers/agents_v2.py` are stateless, matching
`policy_engine_v2.py` and `simulation_v2/` — no DB writes. The existing
`AgentOutput`/`Debate`/`DebateMessage` tables (`app/models.py`) are
reused in spirit (agent role, recommendation, confidence, sequenced
messages) but not literally written to, because `Debate.policy_id` is a
**required** foreign key to the OLD `Policy` table, and the new
candidates from `policy_engine_v2.py` aren't persisted as `Policy` rows
(that's Phase 12 — Scenario/Policy DB model changes for the new
schema). Once Phase 12 lands, wiring these agent outputs into the
existing tables is straightforward — the data shapes already line up
closely.

## API

- `POST /api/agents/v2/analyze` — `{candidate, timeline, topic?,
  impact?, tradeoffs?}` → `{agent_outputs, synthesis, messages, topic}`.
  Use this once you already have a candidate
  (`/api/policies/v2/generate`), its timeline
  (`/api/simulations/v2/run`), and — ideally — its Impact Engine
  (`/api/impact/v2/compute`) and Trade-off Engine
  (`/api/tradeoffs/v2/analyze`) output, so the Policy Synthesizer uses
  real simulated numbers rather than the fast pre-simulation estimate.



Verified end-to-end for deforestation (with budget/deadline), urban
heat (no budget), and the "Namaste" unsupported case.


# Debate (multi-agent, evidence-grounded)

`POST /api/agents/v2/{policy_id}/analyze?topic=...&compare_policy_id=...` now runs a real debate
(`app/agents_v2.py:run_debate`). `GET /api/agents/v2/{policy_id}/context` returns the selected
policy's summary, suggested questions and the policies you can compare against.

```
question -> COORDINATOR (picks 3-6 of 6 agents, with reasons)
         -> ROUND 1  independent positions (LLM, parallel, one call per agent)
         -> ROUND 2  each agent sees the others' arguments: challenge / respond / revise (LLM, parallel)
         -> EVIDENCE VALIDATION (deterministic: every claim checked against the numbered facts)
         -> SYNTHESIS (LLM; unsupported statements removed afterwards) + CONSENSUS label
```

**Evidence layer.** The deterministic agents, cost/impact model and simulation produce numbered
facts (`build_evidence_pack`): your inputs, model baseline, the policy's own modelled effect, a
simulation run *with and without* the policy (so the policy's contribution is separated from the
background trend), direct-vs-supporting effects, and explicit "not available" facts. LLM agents
cite fact ids and never produce simulation numbers.

**Validation** (`validate_claim`): SUPPORTED / PARTIALLY_SUPPORTED / UNSUPPORTED / UNKNOWN. Checks
that numbers appear in the cited facts, that a background trend is not credited to the policy, and
that modelled estimates are not stated as certainties. It does **not** judge whether an argument is
logically sound, only whether it is grounded.

**Failure handling.** A failed or malformed agent reply is reported as `unavailable` and nothing is
written on its behalf. Fewer than two responding agents skips Round 2. A failed synthesizer falls back to
a summary built only from the facts (`generated_by: "data_only"`). No AI configured: every agent is
`unavailable`, the data-only synthesis is shown. The request never fails because of the LLM.

**Coordinator** is rule-based (question type + which agent owns the target measure + which agents'
measures the policy moves), so selection is deterministic and explainable; it makes no LLM call.

**Consensus** is a label (Mostly supportive / Mostly concerned / Divided / Mixed / Not enough agents)
derived from the agents' final positions, with the counts shown. There is no percentage.

**Persistence** reuses `AgentOutput`/`Debate`/`DebateMessage` (no schema change). Their `confidence`
columns now hold the share of that agent's checked statements fully supported by evidence (0-1).

The LLM is called through `app.copilot.call_gemini_json` (same key, model and retry handling as the
Copilot). No LangGraph: the project doesn't use it, so state is a per-debate `DebateState` dict.
The stateless `POST /api/agents/v2/analyze` and `run_agent_debate` are unchanged (deterministic).
