# Policy visualization engine — Phase 2A

Phase 2A turns a selected policy's annual simulation output into typed visual
instructions. It does not change either simulation engine or add new 3D
animations.

## Data flow and provenance

`build_policy_impact_timeline` runs the selected policy and its no-policy
baseline through the same engine, then returns annual indicator values,
units, direction, and a `source` of `simulation_v2` or `legacy_simulation`.
The visualization engine keeps that source intact; it never combines values
or baselines across the two engines.

Intervention-to-indicator relationships come from the V2 intervention
registry. Legacy policy profiles continue to use their existing legacy domain
mapping. `INDICATOR_VISUAL_EFFECTS` in `backend/app/policy_visualization.py`
maps known indicator IDs to reusable effect types and display parameters.
An unregistered intervention or an unmapped indicator is explicitly marked
unsupported.

## Yearly effect contract

`policyImpactAtYear` and `derivePolicyVisualEffects` in
`frontend/lib/futureCity.ts` resolve the selected simulation position. At a
whole year they use that exact annual output. Between whole years they
linearly interpolate baseline and projected values only when both immediately
adjacent annual outputs contain the indicator with matching units and
direction. Missing years, missing neighboring values, and positions outside
the simulation period remain unavailable; values are never extrapolated.
Effects calculate `difference` as `projected - baseline` and classify
improvement using the indicator's `direction`. Intensity is the absolute
selected-year delta divided by the largest absolute annual delta for that
indicator in the same policy timeline. It is `null` when the timeline has no
non-zero reference delta or the selected year lacks valid values.

Each effect carries its intervention and indicator IDs, type, label, values,
unit, intensity/reference, geographic level and availability, provenance,
spatial-support flag, and visual parameters. The future-city page and
`DigitalTwinScene` receive this structured effect set.

## Geographic limits

Current results are modeled city aggregates. Effects are marked `modeled`,
`city` level, and not spatially supported; they are not placed on arbitrary
buildings, roads, wards, or facilities. Existing name-based policy markers
were removed from both the 3D scene and Leaflet map.

## Phase 2B city renderers

`buildPolicyVisualLayers` groups the Phase 2A contract by effect type and
deduplicates repeated indicator totals when calculating layer intensity.
`PolicyEffectRenderers` displays these city-level effects as styled outlines
with a subtle translucent 3D glow around the bounded Pune prototype extent.
Annual intensity drives smooth opacity and scale transitions; the geographic
city meshes are not rebuilt when only the year or policy changes. The
demand-rendered scene invalidates frames only while a transition is active.

Layer checkboxes toggle each effect type. The future-city page uses a single
timeline controller for playback, pause/resume, reset, annual navigation,
manual selection, and 0.5x–4x playback speed. Playback begins at the
simulation's start year and stops at the policy deadline, clamped to the
available simulation period. Manual selection is bounded to that same
start/target interval and can select fractional years; displayed values and
effects resolve from the same timeline position. Legacy and V2 sources remain
separate.

The comparison panel lists alternative policies from the selected policy's
scenario. It compares values at the same city and selected year only when the
simulation source, baseline year, units, direction, and indicator baseline
match. Missing or incompatible indicators are identified rather than
combined. Visual effect summaries remain normalized to each policy's own
maximum annual change and are not a cross-policy ranking.

These outlines are aggregate visual indicators, not verified project
footprints or physical asset transformations. Roof, tree, transport, water,
and waste effects are not assigned to mapped objects because current
simulation results provide no intervention coordinates or ward-level
surfaces. Increasing spatial precision requires verified geodata and is not
inferred by this renderer.

## Validation

From `backend`, run:

```powershell
python -m pytest -q -p no:cacheprovider tests/test_policy_visualization.py
```

From `frontend`, run:

```powershell
npm run test:future-city
npm run build
```

Backend tests exercise annual solar, water, and waste simulation outputs,
combined interventions, unknown actions, and the separate legacy path.
Frontend tests cover exact-year and fractional-year deltas, interpolation
gaps, direction, normalization, missing values, unsupported actions,
effect-type grouping, yearly layer intensity, indicator deduplication,
baseline-compatible policy comparisons, and spatial honesty. The future-city
page was also browser-checked with transport, renewable, waste, and legacy
water/green policies, including timeline controls and layer toggles.
