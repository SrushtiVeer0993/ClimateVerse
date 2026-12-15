import axios from "axios";

export const API_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export const api = axios.create({
  baseURL: API_URL,
});

api.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    const token = localStorage.getItem("cv_token");

    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }

  return config;
});

export interface City {
  id: string;
  name: string;
  country: string;
  state: string;
  latitude: number;
  longitude: number;
  population: number;
  area_sq_km: number;
  is_demo_data: boolean;
}

export interface CopilotRequirement {
  goal_domain?: string | null;
  metric?: string | null;
  direction?: string | null;
  target?: number | null;
  budget?: number | null;
  deadline?: number | null;
  constraints?: string[];
  interventions?: Record<string, any>;
}

// The new, registry-validated requirement Copilot extracts alongside
// the legacy fields above (see backend app/copilot.py:build_structured_requirement).
// This is what the integrated Copilot -> Build Policy -> Policy Designer
// flow actually uses.
export interface StructuredRequirement {
  intent_type: string;
  domain: string | null;
  goal: {
    action: string | null;
    indicator: string | null;
    target_value: number | null;
    target_unit: string | null;
  // percent => decrease | increase; absolute => below | above | at_most | at_least
  target_direction?: string | null;
  target_unit_label?: string | null;
  baseline_value?: number | null;
    baseline_source?: "user_provided" | "model_assumption" | null;
  };
  budget: { value: number; currency: string; unit: string } | null;
  deadline: number | null;
  requested_interventions: string[];
  unsupported_requests: string[];
  constraints: string[];
  location: string | null;
  missing_information: string[];
}

export interface CopilotResponse {
  city: string | null;
  goal: string | null;

  target: number | null;
  budget: number | null;
  deadline: number | null;

  constraints: string[];

  detected_keywords: string[];

  suggested_interventions: Record<string, number>;

  reply: string;

  ai_used: boolean;

  requirement?: CopilotRequirement | null;
  structured_requirement?: StructuredRequirement | null;

  unsupported_interventions?: string[];
  unsupported_requests?: string[];

  intent?: string;

  needs_clarification?: boolean;

  missing_information?: string[];

  correction?: string;

  // True once a goal plus a target (or named interventions) are known.
  // A missing budget never blocks; costs are then shown as estimates.
  ready_to_build?: boolean;

  target_unit?: string | null;
  target_unit_label?: string | null;
  baseline_value?: number | null;
  baseline_source?: "user_provided" | "model_assumption" | null;
  target_direction?: string | null;

  // AI transparency: safe summary only (real errors live in server logs).
  fallback_used?: boolean;
  ai_error?: { category: string; message: string } | null;
  message?: string | null;
}

export interface Scenario {
  id: string;
  city_id: string;
  name: string;
  goal: string;

  // These can legitimately be missing when the user
  // did not specify them.
  target_pct: number | null;
  budget_crore: number | null;

  start_year: number;
  end_year: number;

  interventions: Record<string, number>;
  constraints: string[];

  // Populated when this scenario came from the Copilot ->
  // structured_requirement flow (POST /api/scenarios/v2); null/default
  // for scenarios that predate that flow.
  source?: string;
  domain?: string | null;
  target_indicator?: string | null;
  target_value?: number | null;
  target_unit?: string | null;
  target_unit_label?: string | null;
  baseline_value?: number | null;
  baseline_source?: "user_provided" | "model_assumption" | null;
  deadline?: number | null;
  requested_interventions?: string[];
  unsupported_requests?: string[];
}

export interface Policy {
  id: string;
  scenario_id: string;

  name: string;
  description: string;

  interventions: Record<string, number>;

  cost_crore: number;
  co2_reduction_pct: number;

  aqi_impact: number;
  water_impact_pct: number;

  jobs_created: number;
  gdp_impact_pct: number;

  roi_pct: number;
  renewable_pct: number;
  green_cover_pct: number;

  citizen_acceptance: number;
  implementation_difficulty: number;
  disaster_resilience: number;

  rank: number;
  score: number;

  // Returned by the updated policy engine when applicable.
  from_prompt?: boolean;
  over_budget?: boolean;
  target_achieved?: boolean;
  target_achieved_pct?: number;

  // Present for policies generated via the integrated Copilot flow
  // (source === "v2") — real-unit allocations from the Intervention
  // registry, in addition to the legacy fields above (which are a
  // best-effort bridge for this same policy, computed from these).
  source?: string;
  strategy?: string | null;
  feasible?: boolean | null;

  // V2 card data (from the persisted snapshot).
  feasibility?: PolicyFeasibility | null;
  objective?: string | null;
  target_status?: Record<string, any> | null;
  primary_impact?: Record<string, any> | null;
  intervention_details?: { name: string; explanation: string }[];
  // jobs_created / roi_pct / citizen_acceptance / score are heuristic
  // placeholders for these policies — never present them as predictions.
  heuristic_fields?: string[];
  card?: PolicyCard | null;
  ranking?: {
    rank: number;
    of: number;
    reason: string;
    score: number;
    goal_progress_pct: number | null;
    goal_progress_per_crore: number;
    goal_progress_label: string;
    cost_efficiency_score: number;
    additional_benefits_score: number;
    budget_fit_score: number;
    deadline_feasibility_score: number;
    deadline_assessment: string;
    comparison_above: string | null;
    comparison_below: string | null;
    weights: Record<string, number>;
    components: Record<string, number>;
  } | null;
}

export interface PolicyFeasibility {
  status: "within_budget" | "exceeds_budget" | "no_budget_given";
  label: string;
  within_budget: boolean | null;
  budget_crore: number | null;
  estimated_cost_crore: number;
  headroom_crore: number | null;
}

export interface PlanItem { text: string; source: string }

// Plain-language view of a policy (built by the backend from the stored policy data).
export interface ActionQuantity {
  action: string;
  headline: string;
  cost: string | null;
  role: { kind: "direct" | "protects" | "supports" | "indirect" | "none"; label: string; text: string };
  metrics: { label: string; value: string; basis: string }[];
  warnings: string[];
  not_available: string[];
}

export interface PlainSummary {
  at_a_glance: { question: string; answer: string[] }[];
  quantities: ActionQuantity[];
  title: string | null;
  one_liner: string | null;
  in_short: string | null;
  approach: string | null;
  rank: number | null;
  why_this: string[];
  what_it_does: string[];
  how_implemented: { step: number; title: string; when: string; actions: string[] }[];
  cost: { headline: string; budget_note?: string; breakdown: { item: string; amount: string }[]; note: string };
  timeline: { headline: string; note: string };
  impact: { headline: string; target_note: string | null; budget_hint?: string };
  results: { label: string; before: string; after: string; change: string; better: boolean | null; main: boolean }[];
  results_note: string;
  who_benefits: string[];
  benefits: string[];
  limitations: string[];
  why_suggested: string[];
}

export interface PolicyCard {
  approach: string | null;
  one_liner: string;
  main_actions: string[];
  cost_text: string;
  budget_status: string;
  impact_level: string | null;
  impact_note: string | null;
  best_for: string;
  trade_off: string;
  badges: string[];
}

export interface PolicyDetail {
  plain_summary?: PlainSummary | null;
  policy_id: string;
  scenario_id: string;
  title: string;
  description: string;
  objective: string | null;
  interventions: string[];
  cost: { total_cost_crore: number; budget_crore: number | null; label: string };
  impact: { primary: any; co_benefits: any[]; target: any; basis: string };
  feasibility: PolicyFeasibility;
  implementation_plan: {
    overview: string;
    timeline_assessment: string;
    estimated_duration_years: number;
    implementation_context: {
      city_or_region: string | null;
      goal: string | null;
      target_value: number | null;
      target_unit: string | null;
      target_unit_label?: string | null;
      target_direction: string | null;
      budget_crore: number | null;
      deadline: number | null;
    };
    executive_summary: {
      what_it_does: string;
      strategy_summary: string;
      policy_objective: string;
      how_it_works: string;
      expected_outcome: string;
      why_it_addresses_the_problem: string;
      interventions: string[];
    };
    how_it_works: {
      intervention_id: string; name: string; mechanism: string; quantity: number; unit: string;
      cost_crore: number | null;
      expected_impact: { indicator_name: string; modelled_change: number; unit: string; is_primary: boolean; basis: string }[];
    }[];
    implementation_phases: {
      phase: number; name: string; start_year: number; end_year: number; duration: string; timing_basis: string;
      activities: (PlanItem | string)[];
      deliverables: PlanItem[];
      milestones: string[];
      local_verification: string[];
      responsible_agencies: string[];
    }[];
    responsible_agencies: { role: string; note: string }[];
    stakeholder_note: string;
    required_resources: { category: string; text: string; source: string }[];
    funding_breakdown: {
      total_cost_crore: number; budget_crore: number | null; basis: string;
      by_intervention: { intervention_id: string; name: string; quantity?: number; unit?: string; cost_crore: number; share_pct: number }[];
      by_category: { category: string; cost_crore: number; share_pct: number }[];
    };
    policy_actions: PlanItem[]; regulatory_actions: PlanItem[]; public_participation: PlanItem[];
    dependencies: PlanItem[];
    evaluation_approach: string;
    limitations: string[];
    generated_by: {
      method: string;
      local_model_narrative?: boolean;
      ollama_plan?: boolean;
      ollama_plan_status?: "generated" | "failed" | "unavailable";
      plan_version?: number;
    };
  };
  kpis: {
    name: string;
    indicator: string | null;
    baseline: number | null;
    target: number | null;
    projected: number | null;
    baseline_basis: string;
    projection_basis: string;
    is_primary: boolean;
    measurement_unit: string;
    measurement_frequency: string;
    data_source: string;
    basis: string;
    source: string;
  }[];
  monitoring: { plan: { what_to_measure: string; frequency: string; data_source: string;
                        potential_monitor: string; success_criterion: string }[]; evaluation: string };
  risks: { risk: string; mitigation: string; source: string; probability: null; impact: null; note: string }[];
  assumptions: string[];
  limitations: string[];
  illustrative_metrics: { note: string };
}

export interface SimYear {
  year: number;

  aqi: number;
  co2_mt: number;
  temperature_c: number;

  water_availability_pct: number;
  green_cover_pct: number;

  population: number;

  renewable_pct: number;
  gdp_billion_usd: number;
  employment_index: number;

  ev_adoption_pct: number;
  biodiversity_index: number;

  sustainability_score: number;
  sdg_score: number;

  explanation?: Record<string, string>;
}

// ============================================================
// New registry-based pipeline (see backend docs/ARCHITECTURE.md).
// A "v2" Policy's real timeline/impact/trade-off/agent data — richer
// and more accurate than the legacy bridge fields on Policy above,
// which exist only so pre-existing pages keep working unmodified.
// ============================================================

export type YearStateV2 = { year: number } & Record<string, number>;

export interface TargetImpactV2 {
  indicator: string;
  unit: string;
  baseline: number;
  projected: number;
  absolute_change: number;
  percentage_change: number | null;
  direction: "improved" | "worsened" | "unchanged";
  target?: number;
  target_unit?: string;
  target_gap?: number;
  target_status?: "projected_target_achieved" | "projected_target_not_achieved";
  required_budget_estimate_crore?: number | null;
}

export interface ImpactV2 {
  target_impact: TargetImpactV2 | null;
  co_benefits: TargetImpactV2[];
  improved_co_benefits: TargetImpactV2[];
  worsened_co_benefits: TargetImpactV2[];
}

export interface TradeoffsV2 {
  benefits: { primary: string | null; secondary: string[] };
  costs: { financial_cost_crore: number; resource_requirements: string[] };
  risks: {
    implementation_difficulty: string;
    capacity_utilization: number | null;
    environmental_side_effects: string[];
    social_economic_concerns: string[];
  };
  trade_offs: string[];
}

export interface AgentDebateV2 {
  agent_outputs: Array<{
    agent: string;
    recommendation: string;
    metrics: Record<string, any>;
    risks: string[];
    confidence: number;
  }>;
  synthesis: {
    recommendation: string;
    reasoning: string;
    risks: string[];
    trade_offs: string[];
    confidence: number;
    feasibility: string | null;
    target_achievement: string | null;
  };
  messages: Array<{ sequence: number; agent_name: string; message: string; confidence: number }>;
  topic: string | null;
}

// ---- Debate (app/agents_v2.py:run_debate) ----
export type DebatePosition = "supportive" | "concerned" | "neutral" | "mixed";

export interface DebateEvidenceRef { id: string; kind: string; text: string }

export interface DebateAgentResult {
  agent_key: string;
  agent: string;
  icon: string;
  focus?: string;
  round: 1 | 2;
  status: "ok" | "unavailable";
  error: { category: string; message: string } | null;
  generated_by?: "ollama" | "deterministic";
  assessment_text?: string;
  issues?: {
    problem: string;
    impact: string;
    suggested_solution: string;
    evidence_status: "model_supported" | "planning_assumption" | "needs_verification";
    evidence_ids: string[];
    generated_by?: "ollama" | "deterministic";
    validation_status?: string;
    evidence?: DebateEvidenceRef[];
  }[];
  // round 1
  position?: DebatePosition;
  answer?: string;
  supporting_points?: string[];
  concerns?: string[];
  direct_effects?: string[];
  indirect_effects?: string[];
  implementation_risks?: string[];
  mitigations?: string[];
  monitoring_metrics?: string[];
  uncertainties?: string[];
  // round 2
  challenge_to?: string | null;
  challenge?: string;
  response?: string;
  revised_position?: DebatePosition;
  revision_reason?: string;
  claims?: { text: string; evidence_ids: string[]; type: string }[];
  evidence?: DebateEvidenceRef[];
  evidence_support?: { supported: number; total: number };
  model_data?: { id: string; label: string; text: string }[];
}

export interface DebateEvidenceFact { id: string; kind: string; text: string }

export interface DebateStatement { text: string; status?: string; notes?: string[]; evidence_ids?: string[] }

export interface DebateResult {
  debate_id: string;
  question: string;
  policy: {
    name: string; approach: string | null; one_liner: string | null; cost_text: string; budget_status: string;
    budget_text: string; target_text: string; timeline_text: string; impact_level: string | null;
    main_actions: string[]; rank: number | null; city: string | null;
  };
  coordinator: {
    question_types: string[];
    adversarial: boolean;
    selected: { key: string; agent: string; icon: string; focus: string; reason: string }[];
    skipped: { agent: string; reason: string }[];
  };
  round_1: DebateAgentResult[];
  round_2: DebateAgentResult[];
  challenges: {
    id: string;
    topic: string;
    source_agent: string | null;
    challenged_agents: string[];
    claim_quote: string;
    tension: string;
    evidence_ids: string[];
    references_real_claim: boolean;
  }[];
  evidence_validation: {
    claims: {
      agent: string;
      round: number;
      claim: string;
      status: "SUPPORTED" | "PARTIALLY_SUPPORTED" | "UNSUPPORTED" | "UNKNOWN";
      notes: string[];
      evidence_ids: string[];
      explanation: string;
      metric_values: { id: string; indicator?: string; text: string }[];
    }[];
    summary: Record<string, number>;
    removed_from_final: { where: string; text: string; reason: string }[];
  };
  synthesis: {
    generated_by: "deterministic";
    direct_answer: DebateStatement;
    supporting_arguments: DebateStatement[];
    main_concerns: DebateStatement[];
    implementation_issues: DebateStatement[];
    strongest_disagreement: { between: string[]; summary: string };
    key_tradeoff: DebateStatement;
    addresses_target: { answer: "yes" | "partly" | "no" | "unknown"; text: string; status?: string };
    selection_recommendation: {
      verdict: "choose" | "choose_with_conditions" | "do_not_choose" | "insufficient_evidence";
      reason: DebateStatement;
    } | null;
    alternative: { name: string; text: string } | null;
    recommendation_context: string;
    domain_impacts?: Record<string, string>;
    direct_vs_background?: string;
    economic_implications?: string;
    social_consequences?: string;
    uncertainties_text?: string;
    mitigations?: string[];
    monitoring_metrics?: string[];
    target_evaluable?: string;
    modelled_vs_verified?: string;
  };
  synthesis_error?: { category: string; message: string; guidance?: string } | null;
  consensus: { label: string; explanation: string; responding_agents: number };
  notes: string[];
  ai: { available: boolean; agents_selected: number; agents_responded: number; agents_unavailable?: number };
  duration_seconds: number;
  stage_durations: Record<string, number>;
  evidence: {
    facts: DebateEvidenceFact[];
    simulation: { start_year: number; end_year: number; deadline?: number; horizon_covers_deadline: boolean };
    target: Record<string, unknown> | null;
  };
}

export interface DebateContext {
  policy: DebateResult["policy"];
  suggested_questions: string[];
  has_simulation: boolean;
}
