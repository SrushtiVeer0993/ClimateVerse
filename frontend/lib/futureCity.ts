import type {
  PolicyImpactIntervention,
  PolicyImplementationValue,
  PolicyImpactResult,
  PolicyImpactValue,
  PolicyVisualEffectType,
} from "@/lib/policyImpact";

export type EffectDirection = "beneficial" | "adverse" | "neutral" | "unknown";
export type EffectDataStatus = "supported" | "unavailable";
export type PolicyYearValueResolution = "annual_output" | "linear_interpolation" | "unavailable";

export interface PolicyImpactYearSelection {
  year: number;
  indicators: Record<string, PolicyImpactValue>;
  implementation: PolicyImplementationValue[];
  interpolatedFrom: { startYear: number; endYear: number } | null;
}

export interface PolicyIndicatorComparisonRow {
  id: string;
  name: string;
  unit: string;
  direction: string;
  baselineValue: number | null;
  comparisonBaselineValue: number | null;
  primaryProjectedValue: number | null;
  comparisonProjectedValue: number | null;
  projectedDifference: number | null;
  comparable: boolean;
  reason: string | null;
}

export interface PolicyImpactComparison {
  compatible: boolean;
  reason: string | null;
  rows: PolicyIndicatorComparisonRow[];
}

export interface PolicyVisualEffect {
  id: string;
  sourceInterventionId: string;
  relatedIndicatorId: string;
  visualEffectType: PolicyVisualEffectType;
  displayLabel: string;
  baselineValue: number | null;
  selectedYearValue: number | null;
  difference: number | null;
  unit: string;
  indicatorDirection: string;
  effectDirection: EffectDirection;
  valueResolution: PolicyYearValueResolution;
  normalizedIntensity: number | null;
  normalizationReference: {
    method: "maximum_absolute_annual_delta";
    value: number;
  } | null;
  geographicLevel: PolicyImpactIntervention["visual_effects"][number]["geographic_level"];
  geographicDataAvailability: "available" | "unavailable";
  dataProvenance: "observed" | "modeled" | "illustrative";
  spatiallySupported: boolean;
  visualParameters: Record<string, string | number | boolean>;
  status: EffectDataStatus;
  statusNote: string;
}

export interface UnsupportedPolicyVisualization {
  sourceInterventionId: string;
  displayLabel: string;
  reason: string;
}

export interface PolicyVisualEffectSet {
  selectedYear: number;
  startYear: number;
  deadlineYear: number;
  simulationSource: PolicyImpactResult["source"];
  effects: PolicyVisualEffect[];
  implementation: PolicyImplementationValue[];
  unsupportedInterventions: UnsupportedPolicyVisualization[];
}

const POLICY_VISUAL_EFFECT_TYPES: ReadonlySet<string> = new Set([
  "rooftop_features",
  "vegetation_coverage",
  "transport_infrastructure",
  "water_infrastructure",
  "waste_infrastructure",
  "environmental_overlay",
  "city_indicator",
]);

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function interpolate(left: number, right: number, fraction: number) {
  return left + (right - left) * fraction;
}

export function policyImpactAtYear(
  impact: PolicyImpactResult,
  year: number,
): PolicyImpactYearSelection {
  const unavailable: PolicyImpactYearSelection = {
    year,
    indicators: {},
    implementation: [],
    interpolatedFrom: null,
  };
  if (!isFiniteNumber(year) || year < impact.start_year || year > impact.end_year) return unavailable;

  const exactYear = impact.timeline.find((entry) => entry.year === year);
  if (Number.isInteger(year)) {
    if (!exactYear) return unavailable;
    const indicators: Record<string, PolicyImpactValue> = {};
    for (const [indicatorId, value] of Object.entries(exactYear.indicators)) {
      if (
        isFiniteNumber(value?.baseline)
        && isFiniteNumber(value?.projected)
      ) {
        const delta = value.projected - value.baseline;
        indicators[indicatorId] = {
          ...value,
          delta,
          changed: Math.abs(delta) > 1e-9,
        };
      }
    }
    return { year, indicators, implementation: exactYear.implementation ?? [], interpolatedFrom: null };
  }

  const startYear = Math.floor(year);
  const endYear = Math.ceil(year);
  const start = impact.timeline.find((entry) => entry.year === startYear);
  const end = impact.timeline.find((entry) => entry.year === endYear);
  if (!start || !end || end.year - start.year !== 1) return unavailable;

  const fraction = year - startYear;
  const indicators: Record<string, PolicyImpactValue> = {};
  for (const [indicatorId, startValue] of Object.entries(start.indicators)) {
    const endValue = end.indicators[indicatorId];
    if (
      !endValue
      || startValue.unit !== endValue.unit
      || startValue.direction !== endValue.direction
      || !isFiniteNumber(startValue.baseline)
      || !isFiniteNumber(endValue.baseline)
      || !isFiniteNumber(startValue.projected)
      || !isFiniteNumber(endValue.projected)
    ) continue;

    const baseline = interpolate(startValue.baseline, endValue.baseline, fraction);
    const projected = interpolate(startValue.projected, endValue.projected, fraction);
    const delta = projected - baseline;
    indicators[indicatorId] = {
      ...startValue,
      baseline,
      projected,
      delta,
      changed: Math.abs(delta) > 1e-9,
    };
  }

  const endImplementation = new Map(
    (end.implementation ?? []).map((item) => [item.intervention_id, item]),
  );
  const implementation = (start.implementation ?? []).flatMap((left) => {
    const right = endImplementation.get(left.intervention_id);
    if (!right || left.unit !== right.unit) return [];
    return [{
      ...left,
      planned_quantity: interpolate(left.planned_quantity, right.planned_quantity, fraction),
      cumulative_quantity: interpolate(left.cumulative_quantity, right.cumulative_quantity, fraction),
      annual_quantity: interpolate(left.annual_quantity, right.annual_quantity, fraction),
    }];
  });

  return {
    year,
    indicators,
    implementation,
    interpolatedFrom: { startYear, endYear },
  };
}

export function comparePolicyImpactsAtYear(
  primary: PolicyImpactResult,
  comparison: PolicyImpactResult,
  year: number,
): PolicyImpactComparison {
  if (primary.source !== comparison.source) {
    return {
      compatible: false,
      reason: "Policies use different simulation engines and baselines.",
      rows: [],
    };
  }
  if (primary.start_year !== comparison.start_year) {
    return {
      compatible: false,
      reason: "Policies use different baseline years.",
      rows: [],
    };
  }

  const primaryYear = policyImpactAtYear(primary, year);
  const comparisonYear = policyImpactAtYear(comparison, year);
  const indicatorIds = new Set([
    ...Object.keys(primaryYear.indicators),
    ...Object.keys(comparisonYear.indicators),
  ]);
  const rows = [...indicatorIds].map((id): PolicyIndicatorComparisonRow => {
    const primaryValue = primaryYear.indicators[id];
    const comparisonValue = comparisonYear.indicators[id];
    let reason: string | null = null;
    if (!primaryValue || !comparisonValue) {
      reason = "Annual values are unavailable for both policies at this year.";
    } else if (
      !isFiniteNumber(primaryValue.baseline)
      || !isFiniteNumber(comparisonValue.baseline)
      || !isFiniteNumber(primaryValue.projected)
      || !isFiniteNumber(comparisonValue.projected)
    ) {
      reason = "Annual indicator values are incomplete.";
    } else if (
      primaryValue.unit !== comparisonValue.unit
      || primaryValue.direction !== comparisonValue.direction
    ) {
      reason = "Indicator units or direction differ.";
    } else if (Math.abs(primaryValue.baseline - comparisonValue.baseline) > 1e-6) {
      reason = "The policies use different baseline values.";
    }

    const comparable = reason === null;
    return {
      id,
      name: primaryValue?.name ?? comparisonValue?.name ?? id,
      unit: primaryValue?.unit ?? comparisonValue?.unit ?? "",
      direction: primaryValue?.direction ?? comparisonValue?.direction ?? "",
      baselineValue: primaryValue?.baseline ?? null,
      comparisonBaselineValue: comparisonValue?.baseline ?? null,
      primaryProjectedValue: primaryValue?.projected ?? null,
      comparisonProjectedValue: comparisonValue?.projected ?? null,
      projectedDifference: comparable
        ? comparisonValue.projected - primaryValue.projected
        : null,
      comparable,
      reason,
    };
  });

  return {
    compatible: rows.some((row) => row.comparable),
    reason: rows.some((row) => row.comparable)
      ? null
      : "No indicators share valid annual values and a common baseline at this year.",
    rows,
  };
}

function maximumAnnualDelta(impact: PolicyImpactResult, indicatorId: string) {
  let maximum = 0;
  for (const entry of impact.timeline) {
    const value = entry.indicators[indicatorId];
    if (!value || !isFiniteNumber(value.baseline) || !isFiniteNumber(value.projected)) continue;
    maximum = Math.max(maximum, Math.abs(value.projected - value.baseline));
  }
  return maximum;
}

function effectDirection(delta: number | null, indicatorDirection: string): EffectDirection {
  if (delta === null || (indicatorDirection !== "higher_is_better" && indicatorDirection !== "lower_is_better")) {
    return "unknown";
  }
  if (delta === 0) return "neutral";
  const improves = indicatorDirection === "higher_is_better" ? delta > 0 : delta < 0;
  return improves ? "beneficial" : "adverse";
}

function unsupported(
  intervention: PolicyImpactIntervention,
  reason = intervention.visualization_note,
): UnsupportedPolicyVisualization {
  return {
    sourceInterventionId: intervention.id,
    displayLabel: intervention.name,
    reason: reason || "No supported visual effect mapping is available.",
  };
}

export function derivePolicyVisualEffects(
  impact: PolicyImpactResult,
  selectedYear: number,
): PolicyVisualEffectSet {
  const effects: PolicyVisualEffect[] = [];
  const unsupportedInterventions: UnsupportedPolicyVisualization[] = [];
  const selectedYearData = policyImpactAtYear(impact, selectedYear);

  for (const intervention of impact.visualization.interventions) {
    if (intervention.visualization_status !== "supported" || !intervention.visual_effects?.length) {
      unsupportedInterventions.push(unsupported(intervention));
      continue;
    }

    for (const mapping of intervention.visual_effects) {
      if (!POLICY_VISUAL_EFFECT_TYPES.has(mapping.type)) {
        unsupportedInterventions.push(unsupported(
          intervention,
          `No renderer contract exists for visual effect type "${mapping.type}".`,
        ));
        continue;
      }

      const indicator = selectedYearData.indicators[mapping.indicator_id];
      const hasValues = !!indicator
        && isFiniteNumber(indicator.baseline)
        && isFiniteNumber(indicator.projected);
      const baselineValue = hasValues ? indicator.baseline : null;
      const selectedYearValue = hasValues ? indicator.projected : null;
      const difference = hasValues ? indicator.projected - indicator.baseline : null;
      const maximumDelta = maximumAnnualDelta(impact, mapping.indicator_id);
      const normalizedIntensity = difference !== null && maximumDelta > 0
        ? Math.min(1, Math.abs(difference) / maximumDelta)
        : null;
      const supportedSpatially = mapping.spatial_data_available
        && mapping.geographic_level !== "city";

      effects.push({
        id: `${intervention.id}:${mapping.indicator_id}`,
        sourceInterventionId: intervention.id,
        relatedIndicatorId: mapping.indicator_id,
        visualEffectType: mapping.type,
        displayLabel: mapping.label,
        baselineValue,
        selectedYearValue,
        difference,
        unit: indicator?.unit ?? "",
        indicatorDirection: indicator?.direction ?? "",
        effectDirection: effectDirection(difference, indicator?.direction ?? ""),
        valueResolution: !hasValues
          ? "unavailable"
          : selectedYearData.interpolatedFrom
            ? "linear_interpolation"
            : "annual_output",
        normalizedIntensity,
        normalizationReference: maximumDelta > 0
          ? { method: "maximum_absolute_annual_delta", value: maximumDelta }
          : null,
        geographicLevel: mapping.geographic_level,
        geographicDataAvailability: mapping.spatial_data_available ? "available" : "unavailable",
        dataProvenance: "modeled",
        spatiallySupported: supportedSpatially,
        visualParameters: {
          ...mapping.visual_parameters,
          color: mapping.color,
          ...(normalizedIntensity === null ? {} : { normalized_intensity: normalizedIntensity }),
        },
        status: hasValues ? "supported" : "unavailable",
        statusNote: hasValues
          ? selectedYearData.interpolatedFrom
            ? `Linearly interpolated between annual simulation outputs for ${selectedYearData.interpolatedFrom.startYear} and ${selectedYearData.interpolatedFrom.endYear}.`
            : mapping.spatial_data_available
              ? "Simulation output is modeled; spatial support is limited to the declared geographic level."
              : "Annual modeled city aggregate; no intervention-specific locations are available."
          : `No annual baseline and projected values are available for ${mapping.indicator_id} in ${selectedYear}.`,
      });
    }
  }

  return {
    selectedYear,
    startYear: impact.start_year,
    deadlineYear: impact.deadline ?? impact.end_year,
    simulationSource: impact.source,
    effects,
    implementation: selectedYearData.implementation,
    unsupportedInterventions,
  };
}

export function futureCityMilestones(startYear: number, deadline: number | null, endYear: number) {
  const targetYear = Math.max(startYear, Math.min(endYear, deadline ?? endYear));
  const middleYear = Math.round((startYear + targetYear) / 2);
  return [...new Set([startYear, middleYear, targetYear])];
}
