export interface PolicyImpactLayer {
  id: string;
  domain: string;
  label: string;
  element: string;
  color: string;
  indicator_ids: string[];
  spatial_data_available: boolean;
  geographic_level?: "city" | "ward" | "zone";
  representation?: string;
}

export type PolicyVisualEffectType =
  | "rooftop_features"
  | "vegetation_coverage"
  | "transport_infrastructure"
  | "water_infrastructure"
  | "waste_infrastructure"
  | "environmental_overlay"
  | "city_indicator";

export type PolicyVisualizationStatus = "supported" | "unsupported";

export interface PolicyImpactVisualEffectMapping {
  indicator_id: string;
  type: PolicyVisualEffectType;
  label: string;
  color: string;
  geographic_level: "city" | "ward" | "zone" | "location";
  spatial_data_available: boolean;
  visual_parameters: Record<string, string | number | boolean>;
}

export interface PolicyImpactValue {
  id: string;
  name: string;
  unit: string;
  domain: string;
  direction: string;
  color: string;
  baseline: number;
  projected: number;
  delta: number;
  changed: boolean;
}

export interface PolicyImpactIntervention {
  id: string;
  name: string;
  domain: string;
  quantity: number | null;
  unit: string;
  description: string;
  supported: boolean;
  indicator_ids: string[];
  visual: { element: string; label: string; color: string };
  visualization_status: PolicyVisualizationStatus;
  visualization_note: string;
  visual_effects: PolicyImpactVisualEffectMapping[];
}

export interface PolicyImpactYear {
  year: number;
  indicators: Record<string, PolicyImpactValue>;
  implementation?: PolicyImplementationValue[];
}

export interface PolicyImplementationValue {
  intervention_id: string;
  unit: string;
  planned_quantity: number;
  cumulative_quantity: number;
  annual_quantity: number;
}

export interface PolicyImpactResult {
  available: boolean;
  policy_id: string;
  policy_name: string;
  policy_description: string;
  budget_crore: number | null;
  policy_cost_crore: number | null;
  deadline: number | null;
  source: "legacy_simulation" | "simulation_v2";
  start_year: number;
  end_year: number;
  model_assumptions: boolean;
  spatial_data_available: boolean;
  note: string;
  visualization: {
    mode: string;
    spatial_data_available: boolean;
    note: string;
    interventions: PolicyImpactIntervention[];
    layers: PolicyImpactLayer[];
  };
  timeline: PolicyImpactYear[];
  unsupported_interventions: string[];
  limitations: string[];
}
