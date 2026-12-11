# ClimateVerse — Impact Engine

## Legacy: `app/impact_engine.py`

Computes employment/economic/citizen impact figures from a legacy
simulation run, tied to the old ~14-indicator CO2-centric model.
Untouched by this refactor.

## New: `app/impact_engine_v2.py` (Phase 8)

The authoritative baseline-vs-projected comparison for the new
pipeline, computed from a REAL simulated timeline
(`app/simulation_v2/`) — for the target indicator **and** every
co-benefit indicator the policy's interventions can affect, never just
the one metric the user asked about.

```
compute_full_impact(timeline, allocations, target_indicator, target_value, target_unit, current_budget)
  →
{
  "target_impact": {
    "indicator", "unit", "baseline", "projected",
    "absolute_change", "percentage_change", "direction",
    "target", "target_unit", "target_gap", "target_status",
    "required_budget_estimate_crore"
  },
  "co_benefits": [ ...every other affected indicator... ],
  "improved_co_benefits": [...],
  "worsened_co_benefits": [...]   ← never hidden
}
```

`target_status` is always `"projected_target_achieved"` or
`"projected_target_not_achieved"` — never a claim of guaranteed
real-world achievement. When the policy doesn't touch the target
indicator at all, this is reported as honest zero progress rather than
omitted. When the target isn't achieved and a budget was given,
`required_budget_estimate_crore` gives a rough linear-scaling estimate
of what it would take (spec section 28) — `None` when it can't be
calculated (no progress to extrapolate a rate from).

This is deliberately separate from — and more accurate than —
`app/policy_engine_v2.py`'s `project_indicator_changes()`, which is a
fast, single-step, pre-simulation estimate used only to rank 5–8
candidates cheaply before one is chosen and actually simulated. See
`docs/POLICY_ENGINE_V2.md` for a concrete example where the two
disagreed (and the real Impact Engine's answer was right).

Full detail: **`docs/IMPACT_ENGINE_V2.md`**.

## API

`POST /api/impact/v2/compute` (stateless) and
`GET /api/simulations/v2/{id}/impacts` (persisted) — see `docs/API.md`.
