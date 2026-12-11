# ClimateVerse — Multi-domain Impact Engine v2 (Phase 8)

> Same disclaimer as the other `*_V2.md` docs — all figures trace back
> to a real simulated timeline; nothing here is invented.

`backend/app/impact_engine_v2.py` is the AUTHORITATIVE baseline-vs-
projected comparison, computed from a REAL simulated timeline
(`app/simulation_v2/engine.py` — baseline = year 0, projected = the
final simulated year), for the target indicator **and** every
co-benefit indicator the policy's interventions can affect — not just
the metric the user asked about (spec section 16: "Do not only
calculate the user's target metric").

This is deliberately a separate, later step from
`app/policy_engine_v2.py`'s `project_indicator_changes` /
`evaluate_target_status`, which are a **fast, single-step, pre-simulation
estimate** used only to rank 5–8 candidates against each other cheaply.
Once one candidate is chosen and simulated, `impact_engine_v2.py` is
the accurate source of truth — and it can genuinely disagree with the
fast estimate, because it accounts for `simulation_v2`'s autonomous
background drift and the deadline-based ramp, neither of which the
single-step estimate models. In testing, a forestry policy's fast
estimate showed 4 improving co-benefits; the real Impact Engine showed
only 2 — `forest_cover_pct` and `water_availability_pct` actually
declined once autonomous drift was accounted for, which the fast
estimate couldn't see.

## Output shape

```python
compute_full_impact(timeline, allocations, target_indicator, target_value, target_unit)
```

```json
{
  "target_impact": {
    "indicator": "forest_loss_ha",
    "unit": "hectares/year",
    "baseline": 500,
    "projected": 0.0,
    "absolute_change": -500.0,
    "percentage_change": -100.0,
    "direction": "improved",
    "target": 30.0,
    "target_unit": "percent",
    "target_gap": -70.0,
    "target_status": "projected_target_achieved"
  },
  "co_benefits": [ /* one entry per OTHER affected indicator */ ],
  "improved_co_benefits": [ /* subset that improved */ ],
  "worsened_co_benefits": [ /* subset that worsened — never hidden */ ]
}
```

If a target was given but the policy doesn't touch that indicator at
all, `target_impact` still reports honest zero progress
(`projected_target_not_achieved`, `absolute_change: 0.0`) rather than
being omitted — matching the same "no invented achievement" rule as
`policy_engine_v2.py`'s version.

## API

`POST /api/impact/v2/compute` — `{timeline, allocations,
target_indicator?, target_value?, target_unit?}` → the shape above.
Called automatically as part of the integrated flow (`docs/ARCHITECTURE.md`)
after simulation, before the Trade-off Engine and agents run — see
`docs/AGENTS_V2.md`.
