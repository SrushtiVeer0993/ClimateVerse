import type { PolicyVisualEffect, PolicyVisualEffectSet } from "@/lib/futureCity";
import type { PolicyVisualEffectType } from "@/lib/policyImpact";

export interface PolicyVisualLayer {
  id: PolicyVisualEffectType;
  selectedYear: number;
  displayLabel: string;
  color: string;
  normalizedIntensity: number | null;
  effectDirection: "beneficial" | "adverse" | "neutral" | "mixed" | "unknown";
  effects: PolicyVisualEffect[];
}

export const POLICY_SCENE_RENDERABLE_TYPES: ReadonlySet<PolicyVisualEffectType> = new Set([
  "rooftop_features",
  "vegetation_coverage",
  "transport_infrastructure",
]);

const SCENE_INTERVENTIONS: Partial<Record<PolicyVisualEffectType, ReadonlySet<string>>> = {
  rooftop_features: new Set(["solar_expansion"]),
  vegetation_coverage: new Set(["urban_tree_planting", "reforestation", "habitat_restoration", "tree_plantation"]),
  transport_infrastructure: new Set(["public_transport", "ev_adoption"]),
};

export function policyLayerSceneNote(type: PolicyVisualEffectType) {
  switch (type) {
    case "rooftop_features":
      return "Representative rooftop panels are placed on mapped roofs in proportion to simulated solar buildout; exact sites are illustrative.";
    case "vegetation_coverage":
      return "New trees appear and grow in mapped parks and along mapped streets as planting or restoration quantities build out; placements are illustrative.";
    case "transport_infrastructure":
      return "Representative buses or EV charging stations appear by mapped road corridors as the selected intervention builds out; locations and object counts are illustrative.";
    case "water_infrastructure":
      return "Mapped water features receive an illustrative city-wide indicator cue; no local water works are inferred.";
    default:
      return "No spatial output is available for this indicator; it is shown in the annual metrics only.";
  }
}

function layerColor(effects: PolicyVisualEffect[]) {
  const adverse = effects.find((effect) => effect.effectDirection === "adverse");
  return adverse ? "#e76f63" : String(effects[0]?.visualParameters.color ?? "#8c9a9d");
}

function layerIntensity(effects: PolicyVisualEffect[]) {
  const indicatorEffects = new Map<string, PolicyVisualEffect>();
  for (const effect of effects) {
    if (effect.status !== "supported" || effect.normalizedIntensity === null) continue;
    const current = indicatorEffects.get(effect.relatedIndicatorId);
    if (!current || (effect.normalizedIntensity ?? -1) > (current.normalizedIntensity ?? -1)) {
      indicatorEffects.set(effect.relatedIndicatorId, effect);
    }
  }
  if (!indicatorEffects.size) return null;
  const values = [...indicatorEffects.values()].map((effect) => effect.normalizedIntensity ?? 0);
  return Math.min(1, values.reduce((sum, value) => sum + value, 0) / values.length);
}

function layerDirection(effects: PolicyVisualEffect[]): PolicyVisualLayer["effectDirection"] {
  const directions = new Set(
    effects.filter((effect) => effect.status === "supported").map((effect) => effect.effectDirection),
  );
  if (!directions.size) return "unknown";
  if (directions.size > 1) return "mixed";
  return [...directions][0];
}

export function buildPolicyVisualLayers(
  effectSet: PolicyVisualEffectSet | null,
): PolicyVisualLayer[] {
  if (!effectSet) return [];
  const grouped = new Map<PolicyVisualEffectType, PolicyVisualEffect[]>();
  for (const effect of effectSet.effects) {
    if (effect.spatiallySupported || effect.geographicLevel !== "city") continue;
    const eligibleInterventions = SCENE_INTERVENTIONS[effect.visualEffectType];
    if (!eligibleInterventions?.has(effect.sourceInterventionId)) continue;
    const effects = grouped.get(effect.visualEffectType) ?? [];
    effects.push(effect);
    grouped.set(effect.visualEffectType, effects);
  }

  return [...grouped.entries()].map(([type, effects]) => ({
    id: type,
    selectedYear: effectSet.selectedYear,
    displayLabel: effects[0]?.displayLabel ?? type,
    color: layerColor(effects),
    normalizedIntensity: layerIntensity(effects),
    effectDirection: layerDirection(effects),
    effects,
  }));
}
