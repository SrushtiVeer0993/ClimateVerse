const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const ts = require("typescript");

function loadTypescriptModule(filename) {
  const source = readFileSync(path.join(__dirname, filename), "utf8");
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const loadedModule = { exports: {} };
  new Function("module", "exports", "require", compiled)(loadedModule, loadedModule.exports, require);
  return loadedModule.exports;
}

const {
  comparePolicyImpactsAtYear,
  derivePolicyVisualEffects,
  policyImpactAtYear,
} = loadTypescriptModule("futureCity.ts");
const {
  buildPolicyVisualLayers,
  POLICY_SCENE_RENDERABLE_TYPES,
  policyLayerSceneNote,
} = loadTypescriptModule("policyVisualLayers.ts");
const { getPolicyTimelineTarget } = loadTypescriptModule("usePolicyTimeline.ts");
const { sampleElevation, terrainElevationRange } = loadTypescriptModule("terrain.ts");

test("policy timeline target respects its deadline and simulation bounds", () => {
  assert.equal(getPolicyTimelineTarget(2025, 2050, 2040), 2040);
  assert.equal(getPolicyTimelineTarget(2025, 2050, 2060), 2050);
  assert.equal(getPolicyTimelineTarget(2025, 2050, 2020), 2025);
  assert.equal(getPolicyTimelineTarget(2026, 2050, null), 2050);
});

function terrainGeography(elevations, available = true) {
  return {
    bounds: { south: 0, north: 1, west: 0, east: 1 },
    terrain: { grid_size: 2, elevations_m: elevations, available },
  };
}

test("terrain sampling uses bilinear elevation and caches its range per geography", () => {
  const geography = terrainGeography([[0, 10], [20, 30]]);

  assert.equal(sampleElevation(geography, 0.25, 0.75), 12.5);
  assert.deepEqual(terrainElevationRange(geography), { minimum: 0, maximum: 30 });
  assert.equal(terrainElevationRange(geography), terrainElevationRange(geography));
});

test("terrain sampling renormalizes valid neighbors and falls back safely", () => {
  const partial = terrainGeography([[0, null], [20, 30]]);
  const empty = terrainGeography([[null, null], [null, null]]);
  const unavailable = terrainGeography([[10, 20], [30, 40]], false);

  assert.equal(sampleElevation(partial, 0.5, 0.5), 50 / 3);
  assert.equal(sampleElevation(empty, 0.5, 0.5), 0);
  assert.equal(sampleElevation(unavailable, 0.5, 0.5), 0);
});

function mapping(indicatorId, type, label = indicatorId) {
  return {
    indicator_id: indicatorId,
    type,
    label,
    color: "#123456",
    geographic_level: "city",
    spatial_data_available: false,
    visual_parameters: { render_mode: "citywide_indicator" },
  };
}

function intervention(id, visualEffects, status = "supported") {
  return {
    id,
    name: id,
    visualization_status: status,
    visualization_note: status === "unsupported" ? "No mapping is registered." : "",
    visual_effects: visualEffects,
  };
}

function indicator(baseline, projected, direction = "higher_is_better", unit = "%") {
  return { baseline, projected, direction, unit };
}

function impact({ source = "simulation_v2", interventions, timeline }) {
  return {
    source,
    timeline,
    start_year: timeline.length ? timeline[0].year : 2025,
    end_year: timeline.length ? timeline[timeline.length - 1].year : 2050,
    visualization: { interventions },
  };
}

test("annual effects distinguish rooftop, water, and waste indicator families", () => {
  const result = derivePolicyVisualEffects(impact({
    interventions: [
      intervention("solar_expansion", [mapping("renewable_pct", "rooftop_features")]),
      intervention("rainwater_harvesting", [mapping("water_availability_pct", "water_infrastructure")]),
      intervention("waste_segregation", [mapping("waste_tonnes", "waste_infrastructure")]),
    ],
    timeline: [{
      year: 2030,
      indicators: {
        renewable_pct: indicator(20, 24),
        water_availability_pct: indicator(60, 63),
        waste_tonnes: indicator(1200, 1100, "lower_is_better", "tonnes/year"),
      },
    }],
  }), 2030);

  assert.deepEqual(result.effects.map((effect) => effect.visualEffectType), [
    "rooftop_features",
    "water_infrastructure",
    "waste_infrastructure",
  ]);
  assert.deepEqual(result.effects.map((effect) => effect.difference), [4, 3, -100]);
  assert.deepEqual(result.effects.map((effect) => effect.effectDirection), [
    "beneficial",
    "beneficial",
    "beneficial",
  ]);
  assert.ok(result.effects.every((effect) => !effect.spatiallySupported));
  assert.equal(result.simulationSource, "simulation_v2");
});

test("selected year uses exact annual values and normalizes against observed policy deltas", () => {
  const policy = impact({
    interventions: [intervention("solar_expansion", [mapping("renewable_pct", "rooftop_features")])],
    timeline: [
      { year: 2025, indicators: { renewable_pct: indicator(20, 20) } },
      { year: 2026, indicators: { renewable_pct: indicator(20, 24) } },
      { year: 2027, indicators: { renewable_pct: indicator(20, 28) } },
    ],
  });

  const mid = derivePolicyVisualEffects(policy, 2026).effects[0];
  const end = derivePolicyVisualEffects(policy, 2027).effects[0];
  assert.equal(mid.baselineValue, 20);
  assert.equal(mid.selectedYearValue, 24);
  assert.equal(mid.difference, 4);
  assert.equal(mid.normalizedIntensity, 0.5);
  assert.equal(end.normalizedIntensity, 1);
});

test("legacy source and lower-is-better metrics retain their own baseline semantics", () => {
  const result = derivePolicyVisualEffects(impact({
    source: "legacy_simulation",
    interventions: [intervention("carbon_tax", [mapping("co2_mt", "environmental_overlay")])],
    timeline: [{ year: 2030, indicators: { co2_mt: indicator(30, 27, "lower_is_better", "Mt/year") } }],
  }), 2030);

  assert.equal(result.simulationSource, "legacy_simulation");
  assert.equal(result.effects[0].baselineValue, 30);
  assert.equal(result.effects[0].selectedYearValue, 27);
  assert.equal(result.effects[0].difference, -3);
  assert.equal(result.effects[0].effectDirection, "beneficial");
});

test("combined interventions remain separate and unknown mappings are explicit", () => {
  const result = derivePolicyVisualEffects(impact({
    interventions: [
      intervention("solar_expansion", [mapping("renewable_pct", "rooftop_features")]),
      intervention("waste_segregation", [mapping("waste_tonnes", "waste_infrastructure")]),
      intervention("future_action", [], "unsupported"),
    ],
    timeline: [{
      year: 2030,
      indicators: {
        renewable_pct: indicator(20, 22),
        waste_tonnes: indicator(1000, 950, "lower_is_better", "tonnes/year"),
      },
    }],
  }), 2030);

  assert.deepEqual(result.effects.map((effect) => effect.sourceInterventionId), [
    "solar_expansion",
    "waste_segregation",
  ]);
  assert.equal(result.unsupportedInterventions[0].sourceInterventionId, "future_action");
});

test("missing years and zero-change ranges do not invent values or intensity", () => {
  const policy = impact({
    interventions: [intervention("solar_expansion", [mapping("renewable_pct", "rooftop_features")])],
    timeline: [{ year: 2025, indicators: { renewable_pct: indicator(20, 20) } }],
  });

  const missingYear = derivePolicyVisualEffects(policy, 2026).effects[0];
  const zeroChange = derivePolicyVisualEffects(policy, 2025).effects[0];
  assert.equal(missingYear.status, "unavailable");
  assert.equal(missingYear.baselineValue, null);
  assert.equal(missingYear.selectedYearValue, null);
  assert.equal(missingYear.normalizedIntensity, null);
  assert.equal(zeroChange.normalizedIntensity, null);
  assert.equal(zeroChange.effectDirection, "neutral");
});

test("fractional years interpolate only between valid adjacent annual outputs", () => {
  const policy = impact({
    interventions: [intervention("solar_expansion", [mapping("renewable_pct", "rooftop_features")])],
    timeline: [
      { year: 2025, indicators: { renewable_pct: indicator(20, 22) }, implementation: [{ intervention_id: "solar_expansion", unit: "MW", planned_quantity: 100, cumulative_quantity: 0, annual_quantity: 0 }] },
      { year: 2026, indicators: { renewable_pct: indicator(22, 28) }, implementation: [{ intervention_id: "solar_expansion", unit: "MW", planned_quantity: 100, cumulative_quantity: 20, annual_quantity: 20 }] },
    ],
  });

  const midpoint = policyImpactAtYear(policy, 2025.5);
  const effect = derivePolicyVisualEffects(policy, 2025.5).effects[0];
  assert.equal(midpoint.indicators.renewable_pct.baseline, 21);
  assert.equal(midpoint.indicators.renewable_pct.projected, 25);
  assert.deepEqual(midpoint.interpolatedFrom, { startYear: 2025, endYear: 2026 });
  assert.equal(effect.difference, 4);
  assert.equal(effect.valueResolution, "linear_interpolation");
  assert.equal(midpoint.implementation[0].cumulative_quantity, 10);

  const gap = impact({
    interventions: [intervention("solar_expansion", [mapping("renewable_pct", "rooftop_features")])],
    timeline: [
      { year: 2025, indicators: { renewable_pct: indicator(20, 22) } },
      { year: 2027, indicators: { renewable_pct: indicator(22, 28) } },
    ],
  });
  assert.deepEqual(policyImpactAtYear(gap, 2025.5).indicators, {});
  assert.deepEqual(policyImpactAtYear(policy, 2024.5).indicators, {});
  assert.deepEqual(policyImpactAtYear(policy, 2026.5).indicators, {});
});

test("missing indicator values at either neighbor remain unavailable", () => {
  const policy = impact({
    interventions: [intervention("solar_expansion", [mapping("renewable_pct", "rooftop_features")])],
    timeline: [
      { year: 2025, indicators: { renewable_pct: indicator(20, 22) } },
      { year: 2026, indicators: {} },
    ],
  });

  const effect = derivePolicyVisualEffects(policy, 2025.5).effects[0];
  assert.equal(effect.status, "unavailable");
  assert.equal(effect.valueResolution, "unavailable");
  assert.equal(effect.normalizedIntensity, null);
});

test("scenario comparison requires compatible simulation source and matching baselines", () => {
  const primary = impact({
    interventions: [],
    timeline: [{ year: 2030, indicators: { co2_mt: indicator(30, 27, "lower_is_better", "Mt/year") } }],
  });
  const alternative = impact({
    interventions: [],
    timeline: [{ year: 2030, indicators: { co2_mt: indicator(30, 25, "lower_is_better", "Mt/year") } }],
  });
  const comparison = comparePolicyImpactsAtYear(primary, alternative, 2030);
  assert.equal(comparison.compatible, true);
  assert.equal(comparison.rows[0].baselineValue, 30);
  assert.equal(comparison.rows[0].projectedDifference, -2);

  const differentBaseline = impact({
    interventions: [],
    timeline: [{ year: 2030, indicators: { co2_mt: indicator(31, 25, "lower_is_better", "Mt/year") } }],
  });
  const rejectedBaseline = comparePolicyImpactsAtYear(primary, differentBaseline, 2030);
  assert.equal(rejectedBaseline.compatible, false);
  assert.equal(rejectedBaseline.rows[0].comparable, false);

  const differentSource = comparePolicyImpactsAtYear(
    primary,
    { ...alternative, source: "legacy_simulation" },
    2030,
  );
  assert.equal(differentSource.compatible, false);
  assert.match(differentSource.reason, /different simulation engines/);
});

test("citywide render layers follow policy types, annual intensity, and unique indicators", () => {
  const timeline = [
    {
      year: 2025,
      indicators: {
        renewable_pct: indicator(20, 20),
        water_availability_pct: indicator(60, 60),
        waste_tonnes: indicator(1000, 1000, "lower_is_better", "tonnes/year"),
      },
    },
    {
      year: 2026,
      indicators: {
        renewable_pct: indicator(20, 22),
        water_availability_pct: indicator(60, 62),
        waste_tonnes: indicator(1000, 980, "lower_is_better", "tonnes/year"),
      },
    },
    {
      year: 2030,
      indicators: {
        renewable_pct: indicator(20, 24),
        water_availability_pct: indicator(60, 64),
        waste_tonnes: indicator(1000, 900, "lower_is_better", "tonnes/year"),
      },
    },
  ];
  const interventions = [
    intervention("solar_expansion", [mapping("renewable_pct", "rooftop_features")]),
    intervention("wind_energy", [mapping("renewable_pct", "rooftop_features")]),
    intervention("rainwater_harvesting", [mapping("water_availability_pct", "water_infrastructure")]),
    intervention("waste_management", [mapping("waste_tonnes", "waste_infrastructure")]),
  ];
  const policy = impact({ interventions, timeline });
  const atBaseline = buildPolicyVisualLayers(derivePolicyVisualEffects(policy, 2025));
  const atMidpoint = buildPolicyVisualLayers(derivePolicyVisualEffects(policy, 2026));
  const atTarget = buildPolicyVisualLayers(derivePolicyVisualEffects(policy, 2030));

  assert.deepEqual(atBaseline.map((layer) => layer.id), [
    "rooftop_features",
  ]);
  assert.equal(atBaseline[0].normalizedIntensity, 0);
  assert.equal(atMidpoint[0].normalizedIntensity, 0.5);
  assert.equal(atTarget[0].normalizedIntensity, 1);
  assert.equal(atMidpoint[0].selectedYear, 2026);
  assert.equal(atTarget[0].effects.length, 1);
  assert.ok(atTarget.every((layer) => layer.effects.every((effect) => !effect.spatiallySupported)));

  const unsupportedPolicy = impact({
    interventions: [intervention("unknown_action", [], "unsupported")],
    timeline,
  });
  const unsupportedEffects = derivePolicyVisualEffects(unsupportedPolicy, 2030);
  assert.deepEqual(buildPolicyVisualLayers(unsupportedEffects), []);
  assert.equal(unsupportedEffects.unsupportedInterventions[0].sourceInterventionId, "unknown_action");

  const spatialOnlySet = {
    ...derivePolicyVisualEffects(policy, 2030),
    effects: derivePolicyVisualEffects(policy, 2030).effects.map((effect) => ({
      ...effect,
      geographicLevel: "location",
      spatiallySupported: true,
    })),
  };
  assert.deepEqual(buildPolicyVisualLayers(spatialOnlySet), []);
});

test("supported solar, tree, bus, and EV interventions retain policy-specific scene layers", () => {
  const cases = [
    ["solar_expansion", "renewable_pct", "rooftop_features", 20, 23, "higher_is_better", "%", "MW", 100],
    ["urban_tree_planting", "temperature_c", "vegetation_coverage", 27.5, 27.1, "lower_is_better", "°C", "trees", 1000],
    ["tree_plantation", "temperature_c", "vegetation_coverage", 27.5, 27.1, "lower_is_better", "°C", "trees", 1000],
    ["public_transport", "transport_emissions", "transport_infrastructure", 6.4, 6.1, "lower_is_better", "million tonnes CO2e/year", "buses", 10],
    ["ev_adoption", "transport_emissions", "transport_infrastructure", 6.4, 6.2, "lower_is_better", "million tonnes CO2e/year", "vehicles", 100],
  ];

  for (const [interventionId, indicatorId, layerId, baseline, projected, direction, unit, implementationUnit, quantity] of cases) {
    const policy = impact({
      interventions: [intervention(interventionId, [mapping(indicatorId, layerId)])],
      timeline: [
        {
          year: 2025,
          indicators: { [indicatorId]: indicator(baseline, baseline, direction, unit) },
          implementation: [{ intervention_id: interventionId, unit: implementationUnit, planned_quantity: quantity, cumulative_quantity: 0, annual_quantity: 0 }],
        },
        {
          year: 2040,
          indicators: { [indicatorId]: indicator(baseline, projected, direction, unit) },
          implementation: [{ intervention_id: interventionId, unit: implementationUnit, planned_quantity: quantity, cumulative_quantity: quantity, annual_quantity: quantity / 15 }],
        },
      ],
    });
    const effectSet = derivePolicyVisualEffects(policy, 2040);
    const layers = buildPolicyVisualLayers(effectSet);

    assert.deepEqual(layers.map((layer) => layer.id), [layerId], interventionId);
    assert.equal(layers[0].effects[0].sourceInterventionId, interventionId);
    assert.equal(effectSet.implementation[0].cumulative_quantity, quantity);
  }
});

test("scene responses are restricted to mapped feature families and disclose their modeled scope", () => {
  assert.deepEqual([...POLICY_SCENE_RENDERABLE_TYPES], [
    "rooftop_features",
    "vegetation_coverage",
    "transport_infrastructure",
  ]);
  assert.match(policyLayerSceneNote("transport_infrastructure"), /mapped road corridors/);
  assert.match(policyLayerSceneNote("rooftop_features"), /exact sites are illustrative/);
});

