"use client";

import { useState } from "react";
import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import {
  Sparkles,
  LoaderCircle,
  Target,
  Calendar,
  Wallet,
  Orbit,
} from "lucide-react";

import AppShell from "@/components/AppShell";
import PolicyDetail from "@/components/PolicyDetail";
import { Card, Button } from "@/components/ui";
import { ErrorState, Skeleton } from "@/components/Kpi";
import { api } from "@/lib/api";
import { useAppStore } from "@/lib/store";

const PRIORITIES = [
  { key: "balanced", label: "Balanced" },
  { key: "cost", label: "Lowest cost" },
  { key: "co2", label: "Biggest pollution cut" },
  { key: "jobs", label: "Most new jobs" },
];

function formatInterventionName(key: string) {
  return key
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatValue(value: any, fallback = "Not specified") {
  if (value === null || value === undefined || value === "") {
    return fallback;
  }

  return String(value);
}

export default function PolicyDesignerPage() {
  const router = useRouter();
  const qc = useQueryClient();

  const { scenarioId, setPolicy, setScenario, setCity } = useAppStore();

  const [priority, setPriority] = useState("balanced");
  // The generated list stays in the react-query cache while a policy is open,
  // so "Back to Policies" restores it without regenerating anything.
  const [openPolicyId, setOpenPolicyId] = useState<string | null>(null);

  const {
    data: scenario,
    isLoading: scenarioLoading,
  } = useQuery({
    queryKey: ["scenario", scenarioId],
    queryFn: async () =>
      (await api.get(`/api/scenarios/${scenarioId}`)).data,
    enabled: !!scenarioId,
  });

  const {
    data: policies,
    isLoading: policiesLoading,
    isError,
    refetch,
  } = useQuery({
    queryKey: ["policies", scenarioId],
    queryFn: async () =>
      (await api.get(`/api/policies/scenario/${scenarioId}`)).data,
    enabled: !!scenarioId,
  });

  const generateMutation = useMutation({
  mutationFn: async () => {
    if (!scenarioId) {
      throw new Error("No scenario is selected.");
    }

    console.log("Generating policies...");
    console.log("Scenario ID:", scenarioId);

    // ONE authoritative policy-generation pipeline: Policy Engine V2
    // (app/policy_engine_v2.py) — dynamic candidates from the
    // Intervention registry, deduplicated, no fixed templates. Every
    // generated candidate is immediately persisted as a Policy row
    // (same table/shape the rest of this page already reads), so
    // nothing else on this page needs to change to consume it.
    const response = await api.post(
      `/api/scenarios/v2/${scenarioId}/policies/generate-and-save`,
      null,
      { params: { num_candidates: 8 } }
    );

    console.log(
      "Policy generation response:",
      response.data
    );

    if (!response.data?.supported) {
      throw new Error(
        response.data?.reason ||
          "No feasible policies could be generated for this requirement."
      );
    }

    return response.data;
  },

  onSuccess: (data) => {
    console.log(
      "Policy generation successful:",
      data
    );

    qc.invalidateQueries({
      queryKey: ["policies", scenarioId],
    });
  },

  onError: (error: any) => {
    console.error(
      "========== POLICY GENERATION ERROR =========="
    );

    console.error(
      "Status:",
      error?.response?.status
    );

    console.error(
      "Backend response:",
      error?.response?.data
    );

    console.error(
      "Message:",
      error?.message
    );

    console.error(
      "Full error:",
      error
    );

    console.error(
      "=============================================="
    );
  },
});

  const optimizeMutation = useMutation({
    mutationFn: async (p: string) =>
      (
        await api.post("/api/policies/optimize", {
          scenario_id: scenarioId,
          priority: p,
        })
      ).data,

    onSuccess: () => {
      qc.invalidateQueries({
        queryKey: ["policies", scenarioId],
      });
    },
  });

  const requirementInterventions =
    scenario?.interventions &&
    typeof scenario.interventions === "object"
      ? Object.entries(
          scenario.interventions as Record<string, number>
        ).filter(([, value]) => Number(value) > 0)
      : [];

  if (!scenarioId) {
    return (
      <AppShell
        title="Policy Designer"
        subtitle="Your goal â†’ possible plans"
      >
        <Card className="text-center py-12">
          <p className="text-ink-300 mb-4">
            No scenario is selected.
          </p>

          <Button onClick={() => router.push("/copilot")}>
            Start with AI Copilot
          </Button>
        </Card>
      </AppShell>
    );
  }

  if (openPolicyId) {
    return (
      <AppShell
        title="Policy Designer"
        subtitle="What the selected policy could involve"
      >
        <PolicyDetail
          policyId={openPolicyId}
          onBack={() => setOpenPolicyId(null)}
        />
      </AppShell>
    );
  }

  return (
    <AppShell
      title="Policy Designer"
      subtitle="Your goal â†’ possible plans"
    >
      {/* ============================================================
          REQUIREMENT
          ============================================================ */}

      {scenarioLoading ? (
        <Skeleton className="h-44 mb-6" />
      ) : scenario ? (
        <Card className="mb-6">
          <div className="flex flex-wrap items-start justify-between gap-4 mb-5">
            <div>
              <div className="flex items-center gap-2">
                <Target className="h-4 w-4 text-emerald-400" />

                <h2 className="font-display text-lg">
                  Your goal
                </h2>
              </div>

              <p className="text-xs text-ink-500 mt-1">
                These are the changes and limits you asked us to consider.
              </p>
            </div>

            <span className="rounded-full bg-emerald-500/10 border border-emerald-500/20 px-3 py-1 text-[11px] text-emerald-300">
              Scenario
            </span>
          </div>

          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-xl bg-base-900/60 border border-emerald-500/10 px-3 py-3">
              <p className="text-[11px] text-ink-500 mb-1">
                Goal
              </p>

              <p className="text-sm text-ink-200">
                {formatValue(scenario.goal)}
              </p>
            </div>

            <div className="rounded-xl bg-base-900/60 border border-emerald-500/10 px-3 py-3">
              <div className="flex items-center gap-1.5 text-[11px] text-ink-500 mb-1">
                <Target className="h-3 w-3" />
                Target
              </div>

              <p className="text-sm text-ink-200">
                {scenario.target_value != null
                  ? `${scenario.target_value} ${scenario.target_unit_label || ""}`
                  : "Budget-only options"}
              </p>
            </div>

            <div className="rounded-xl bg-base-900/60 border border-emerald-500/10 px-3 py-3">
              <div className="flex items-center gap-1.5 text-[11px] text-ink-500 mb-1">
                <Wallet className="h-3 w-3" />
                Budget
              </div>

              <p className="text-sm text-ink-200">
                {scenario.budget_crore === null ||
                scenario.budget_crore === undefined
                  ? "Not specified"
                  : `₹${scenario.budget_crore} crore`}
              </p>
            </div>

            <div className="rounded-xl bg-base-900/60 border border-emerald-500/10 px-3 py-3">
              <div className="flex items-center gap-1.5 text-[11px] text-ink-500 mb-1">
                <Calendar className="h-3 w-3" />
                Deadline
              </div>

              <p className="text-sm text-ink-200">
                {formatValue(scenario.end_year)}
              </p>
            </div>
          </div>

          {requirementInterventions.length > 0 && (
            <div className="mt-4 rounded-xl bg-base-900/60 border border-emerald-500/10 px-3 py-3">
              <p className="text-[11px] text-ink-500 mb-2">
                Requested interventions
              </p>

              <div className="flex flex-wrap gap-2">
                {requirementInterventions.map(
                  ([key, value]) => (
                    <span
                      key={key}
                      className="rounded-full bg-emerald-500/10 border border-emerald-500/15 px-2.5 py-1 text-[11px] text-emerald-300"
                    >
                      {formatInterventionName(key)}
                      {" · "}
                      {value}%
                    </span>
                  )
                )}
              </div>
            </div>
          )}

          {scenario.source === "v2" && scenario.domain && (
            <div className="mt-4 rounded-xl bg-base-900/60 border border-emerald-500/10 px-3 py-3">
              <p className="text-[11px] text-ink-500 mb-2">
                Climate domain &amp; indicator
              </p>

              <div className="flex flex-wrap gap-2 text-[11px]">
                <span className="rounded-full bg-emerald-500/10 border border-emerald-500/15 px-2.5 py-1 text-emerald-300">
                  {formatInterventionName(scenario.domain)}
                </span>

                {scenario.target_indicator && (
                  <span className="rounded-full bg-emerald-500/10 border border-emerald-500/15 px-2.5 py-1 text-emerald-300">
                    {formatInterventionName(scenario.target_indicator)}
                  </span>
                )}

                {Array.isArray(scenario.requested_interventions) &&
                  scenario.requested_interventions.map((key: string) => (
                    <span
                      key={key}
                      className="rounded-full bg-base-800 border border-emerald-500/10 px-2.5 py-1 text-ink-300"
                    >
                      {formatInterventionName(key)}
                    </span>
                  ))}
              </div>
            </div>
          )}
        </Card>
      ) : null}

      {/* ============================================================
          POLICY CONTROLS
          ============================================================ */}

      <div className="flex flex-wrap items-center justify-between gap-4 mb-6">
        <div>
          {scenario?.source === "v2" ? (
            <div className="mb-2 max-w-xl">
              <p className="text-xs font-medium text-ink-300 mb-1">How we rank these plans</p>
              <p className="text-xs text-ink-500">
                We first prefer plans within your budget, then plans that{" "}
                {scenario?.target_value == null && scenario?.target_pct == null
                  ? "fit your budget, deliver more benefits for the cost, and add useful extra benefits"
                  : "get closest to your target"},
                {" "}then plans with more extra benefits. If results are similar, the lower-cost plan ranks higher.
                Each plan explains what sets it apart.
              </p>
            </div>
          ) : (
            <>
              <p className="text-xs text-ink-500 mb-2">
                Ranking priority
              </p>

              <div className="flex flex-wrap items-center gap-2">
                {PRIORITIES.map((p) => (
                  <button
                    key={p.key}
                    onClick={() => {
                      setPriority(p.key);
                      optimizeMutation.mutate(p.key);
                    }}
                    disabled={optimizeMutation.isPending}
                    className={`rounded-full px-4 py-2 text-sm border transition-colors ${
                      priority === p.key
                        ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                        : "border-emerald-500/10 text-ink-400 hover:bg-base-800"
                    }`}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
            </>
          )}
        </div>

        <Button
          onClick={() => generateMutation.mutate()}
          disabled={generateMutation.isPending}
        >
          {generateMutation.isPending ? (
            <LoaderCircle className="h-4 w-4 animate-spin" />
          ) : (
            <Sparkles className="h-4 w-4" />
          )}

          Generate policies
        </Button>
      </div>

      {/* ============================================================
          POLICY GENERATION ERROR
          ============================================================ */}

      {generateMutation.isError && (
  <div className="mb-5 rounded-xl border border-signal-coral/20 bg-signal-coral/5 px-4 py-3 text-sm text-signal-coral">
    <p className="font-medium">
      Unable to generate policies.
    </p>

    <p className="mt-1 text-xs break-words">
      {(
        generateMutation.error as any
      )?.response?.data?.detail ||
        (generateMutation.error as any)?.message ||
        "Unknown backend error"}
    </p>
  </div>
)}

      {generateMutation.data?.note && (
        <div className="mb-5 rounded-xl border border-signal-amber/20 bg-signal-amber/5 px-4 py-3 text-sm text-signal-amber">
          {generateMutation.data.note}
        </div>
      )}

      {/* ============================================================
          LOADING
          ============================================================ */}

      {(policiesLoading || scenarioLoading) && (
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-60" />
          ))}
        </div>
      )}

      {/* ============================================================
          ERROR
          ============================================================ */}

      {!policiesLoading &&
        !scenarioLoading &&
        isError && (
          <ErrorState
            message="Couldn't load policies."
            onRetry={() => refetch()}
          />
        )}

      {/* ============================================================
          EMPTY
          ============================================================ */}

      {!policiesLoading &&
        !scenarioLoading &&
        !isError &&
        policies?.length === 0 && (
          <Card className="text-center py-10">
            <p className="text-ink-400 mb-4">
              No policies yet for this scenario.
            </p>

            <Button
              onClick={() => generateMutation.mutate()}
              disabled={generateMutation.isPending}
            >
              {generateMutation.isPending ? (
                <LoaderCircle className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}

              Generate policies
            </Button>
          </Card>
        )}

      {/* ============================================================
          POLICY CARDS
          ============================================================ */}

      {!policiesLoading &&
        !scenarioLoading &&
        policies?.length > 0 && (
          <div>
            <div className="flex items-center justify-between mb-4">
              <div>
                <h2 className="font-display text-lg">
                  Generated Policies
                </h2>

                <p className="text-xs text-ink-500">
                  Select a plan to view its implementation details.
                </p>
              </div>

              <span className="text-xs text-ink-500">
                {policies.length} options
              </span>
            </div>

            <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
              {policies.map((p: any) => {
                const displayedRank = p.ranking?.rank ?? p.rank;
                const policyDetails: { name: string; explanation: string }[] = Array.isArray(p.intervention_details)
                  ? p.intervention_details
                  : Array.isArray(p.card?.main_actions)
                    ? p.card.main_actions.map((name: string) => ({ name, explanation: "" }))
                    : Array.isArray(p.interventions_v2)
                      ? p.interventions_v2.map((id: string) => ({ name: formatInterventionName(id), explanation: "" }))
                      : p.interventions && typeof p.interventions === "object"
                        ? Object.keys(p.interventions)
                          .filter((key) => Number(p.interventions[key]) > 0)
                          .map((key) => ({ name: formatInterventionName(key), explanation: "" }))
                        : [];
                const impactLevel = p.card?.impact_level;
                const displayedImpact = impactLevel === "High"
                  ? "High"
                  : impactLevel === "Moderate"
                    ? "Medium"
                    : impactLevel
                      ? "Low"
                      : "Not available";
                const impactColor = displayedImpact === "High"
                  ? "text-emerald-300"
                  : displayedImpact === "Medium"
                    ? "text-signal-sky"
                    : "text-signal-amber";
                const estimatedCost = p.card?.cost_text
                  ?? (p.feasibility
                    ? `₹${Number(p.feasibility.estimated_cost_crore).toLocaleString("en-IN", { maximumFractionDigits: 2 })} crore`
                    : p.cost_crore != null
                      ? `₹${Number(p.cost_crore).toLocaleString("en-IN", { maximumFractionDigits: 2 })} crore`
                      : "Not available");

                return (
                  <Card
                    key={p.id}
                    className="flex flex-col cursor-pointer transition-colors hover:border-emerald-500/40 hover:bg-base-800/40"
                    role="button"
                    tabIndex={0}
                    onClick={() => setOpenPolicyId(p.id)}
                    onKeyDown={(e: React.KeyboardEvent) => {
                      if (e.key === "Enter") setOpenPolicyId(p.id);
                    }}
                  >
                    <div className="grid grid-cols-2 gap-4">
                      <div>
                        <p className="text-[11px] text-ink-500 mb-1">Rank</p>
                        <p className="rounded-full bg-emerald-500/15 text-emerald-300 text-xs inline-flex px-2.5 py-1">
                          Rank #{displayedRank}
                        </p>
                      </div>
                      <div>
                        <p className="text-[11px] text-ink-500 mb-1">Plan Type</p>
                        <p className="text-sm font-medium text-ink-100">{p.name}</p>
                      </div>
                      <div className="col-span-2">
                        <p className="text-[11px] text-ink-500 mb-1">Policy / Main Intervention</p>
                        <div className="space-y-2">
                          {policyDetails.length > 0 ? policyDetails.map((intervention) => (
                            <div key={intervention.name}>
                              <p className="text-sm font-medium text-ink-100">{intervention.name}</p>
                              {intervention.explanation && (
                                <p className="mt-0.5 line-clamp-3 text-xs leading-5 text-ink-400">
                                  {intervention.explanation}
                                </p>
                              )}
                            </div>
                          )) : (
                            <span className="text-sm text-ink-400">Not available</span>
                          )}
                        </div>
                      </div>
                      <div>
                        <p className="text-[11px] text-ink-500 mb-1">Estimated Cost</p>
                        <p className="text-sm font-medium text-ink-100">{estimatedCost}</p>
                      </div>
                      <div>
                        <p className="text-[11px] text-ink-500 mb-1">Expected Impact</p>
                        <p className={`text-sm font-medium ${impactColor}`}>{displayedImpact}</p>
                      </div>
                    </div>

                    {p.source === "v2" && (
                      <p className="mt-4 mb-3 text-xs font-medium text-emerald-300">
                        View Implementation →
                      </p>
                    )}

                    <div className="mt-auto">
                      <Button
                        className="mb-2 w-full !text-xs"
                        onClick={(e) => {
                          e.stopPropagation();
                          setPolicy(p.id);
                          setScenario(p.scenario_id || scenarioId || "");
                          if (scenario?.city_id) setCity(scenario.city_id);
                          router.push(`/digital-twin/future/${encodeURIComponent(p.id)}`);
                        }}
                      >
                        <Orbit className="h-4 w-4" /> Explore 3D Future
                      </Button>
                      <Button
                        variant="outline"
                        className="w-full !text-xs"
                        onClick={(e) => {
                          e.stopPropagation();
                          setPolicy(p.id);
                          router.push("/debate");
                        }}
                      >
                        Debate this
                      </Button>
                    </div>
                  </Card>
                );
              })}
            </div>
          </div>
        )}
    </AppShell>
  );
}
