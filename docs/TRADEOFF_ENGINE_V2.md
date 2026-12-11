# ClimateVerse — Trade-off Engine v2 (Phase 10)

> Same disclaimer as the other `*_V2.md` docs.

`backend/app/tradeoff_engine.py` structures a candidate's BENEFITS,
COSTS, RISKS and TRADE-OFFS (spec section 17), built entirely from
real numbers already computed by `app/policy_engine_v2.py`
(allocations, `total_cost_crore`, `validate_policy()` issues) and
`app/impact_engine_v2.py` (`target_impact`, `co_benefits`). It never
invents a risk or hides a negative impact —
`risks.environmental_side_effects` is always populated straight from
`worsened_co_benefits`, even when that makes the policy look worse.

## Output shape

```python
analyze_tradeoffs(candidate, impact)
```

```json
{
  "benefits": {
    "primary": "forest_loss_ha: improved (-100.0%)",
    "secondary": ["biodiversity_index: improved (5.95%)", "..."]
  },
  "costs": {
    "financial_cost_crore": 200.0,
    "resource_requirements": ["2,000.0 hectares_protected of Forest Protection", "..."]
  },
  "risks": {
    "implementation_difficulty": "low",
    "capacity_utilization": 0.04,
    "environmental_side_effects": ["forest_cover_pct: worsened (-2.01%)", "..."],
    "social_economic_concerns": []
  },
  "trade_offs": [
    "₹200.0 crore invested for a 100.0% projected improvement in forest_loss_ha (benefits vs. cost)",
    "Gains on the target indicator come alongside projected declines elsewhere (environmental vs. economic/other effects): forest_cover_pct, water_availability_pct",
    "Upfront cost is offset over time by co-benefits that build up gradually across the simulation window (short-term cost vs. long-term benefit): biodiversity_index, carbon_sequestration"
  ]
}
```

`implementation_difficulty` is derived from real allocation data
(average `quantity / max_quantity` across the policy's interventions —
the same capacity-utilization heuristic `agents_v2.py`'s Social Agent
uses), not a subjective guess: `"low"` < 30%, `"moderate"` 30–70%,
`"high"` ≥ 70% of feasible capacity.

## How this feeds the Policy Synthesizer

`agents_v2.py`'s `policy_synthesizer()` takes `impact` and `tradeoffs`
as optional arguments. When provided (i.e. the candidate has been
simulated), they become the AUTHORITATIVE source for the synthesis's
`target_achievement`, `cost_crore`, `benefits`, `costs`, and
`trade_offs` fields — overriding the candidate's own fast
pre-simulation `evaluation` field. This is the correct pipeline order:

```
candidates (fast estimate, policy_engine_v2.py)
  -> pick one
  -> simulate (simulation_v2/)
  -> Impact Engine (impact_engine_v2.py)     <- real baseline/projected
  -> Trade-off Engine (tradeoff_engine.py)   <- real benefits/costs/risks
  -> multi-agent analysis (agents_v2.py)     <- uses the above, not the fast estimate
```

## API

`POST /api/tradeoffs/v2/analyze` — `{candidate, impact}` → the shape
above. Called automatically as part of
the integrated flow (`docs/ARCHITECTURE.md`), between the Impact Engine and the
agent debate.
