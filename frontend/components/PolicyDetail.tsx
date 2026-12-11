"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  IndianRupee,
  MapPin,
  ShieldAlert,
  Users2,
} from "lucide-react";

import { Button, Card } from "@/components/ui";
import { ErrorState, Skeleton } from "@/components/Kpi";
import { api, PlanItem, PolicyDetail as PolicyDetailData } from "@/lib/api";
import { useAppStore } from "@/lib/store";

function itemText(item: PlanItem | string) {
  return typeof item === "string" ? item : item.text;
}

function crore(value: number) {
  return `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })} cr`;
}

function measure(value: number | null, unit: string) {
  if (value == null) return "Not available";
  return `${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })} ${unit}`;
}

function ImplementationPlanView({ data }: { data: PolicyDetailData }) {
  const plan = data.implementation_plan;
  const context = plan.implementation_context;
  const generatedWithOllama = plan.generated_by.ollama_plan;
  const phases = plan.implementation_phases.slice(0, 5);
  const primaryKpi = data.kpis.find((kpi) => kpi.is_primary);
  const deliveryKpis = data.kpis
    .filter((kpi) => !kpi.indicator)
    .slice(0, 3);
  const risks = data.risks
    .filter((risk, index, list) => list.findIndex(
      (candidate) => candidate.risk === risk.risk
    ) === index)
    .slice(0, 3);

  return (
    <div className="space-y-5">
      <Card className="overflow-hidden border-emerald-500/20 bg-gradient-to-br from-emerald-500/10 via-base-900 to-base-900">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl">
            <p className="text-xs uppercase tracking-[0.16em] text-emerald-300 mb-2">What this policy will do</p>
            <h2 className="font-display text-2xl">{data.title}</h2>
            <p className="mt-3 text-sm leading-6 text-ink-200">
              {plan.executive_summary.policy_objective}
            </p>
          </div>
          <span className={`rounded-full border px-3 py-1 text-[11px] ${
            generatedWithOllama
              ? "border-emerald-500/30 text-emerald-300"
              : "border-signal-amber/30 text-signal-amber"
          }`}>
            {generatedWithOllama ? "Policy-specific explanation" : "Based on the selected actions"}
          </span>
        </div>
        <div className="mt-4 border-t border-white/5 pt-4">
          <p className="text-[11px] font-medium uppercase tracking-wide text-ink-500">How it works</p>
          <p className="mt-1.5 max-w-4xl text-sm leading-6 text-ink-300">
            {plan.executive_summary.how_it_works}
          </p>
        </div>
        <div className="mt-5 flex flex-wrap gap-2 border-t border-white/5 pt-4 text-xs text-ink-300">
          {context.city_or_region && (
            <span className="inline-flex items-center gap-1 rounded-full bg-base-800 px-3 py-1.5">
              <MapPin className="h-3.5 w-3.5 text-emerald-300" />{context.city_or_region}
            </span>
          )}
          {context.target_value != null && (
            <span className="rounded-full bg-base-800 px-3 py-1.5">
              Goal: {context.target_direction ? `${context.target_direction} ` : ""}
              {context.target_value}{context.target_unit === "percent" ? "%" : context.target_unit_label ? ` ${context.target_unit_label}` : context.target_unit ? ` ${context.target_unit}` : ""}
            </span>
          )}
          <span className="rounded-full bg-base-800 px-3 py-1.5">
            Estimated cost: {crore(plan.funding_breakdown.total_cost_crore)}
          </span>
          {context.deadline && (
            <span className="rounded-full bg-base-800 px-3 py-1.5">User deadline: {context.deadline}</span>
          )}
        </div>
      </Card>

      {primaryKpi && (
        <Card>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h3 className="font-display text-lg">How success will be measured</h3>
              <p className="mt-1 text-sm text-ink-300">{plan.executive_summary.expected_outcome}</p>
            </div>
          </div>
          <p className="mt-4 text-sm font-medium text-ink-200">{primaryKpi.name}</p>
          <div className="mt-3 grid gap-3 sm:grid-cols-3">
            {[
              { label: "Baseline", value: primaryKpi.baseline, note: primaryKpi.baseline_basis },
              {
                label: "User target",
                value: primaryKpi.target,
                note: primaryKpi.target == null ? primaryKpi.basis : "Calculated from the requested target and model baseline.",
              },
              { label: "Projected outcome", value: primaryKpi.projected, note: primaryKpi.projection_basis },
            ].map((item) => (
              <div key={item.label} className="rounded-lg bg-base-800/80 p-3">
                <p className="text-[11px] uppercase tracking-wide text-ink-500">{item.label}</p>
                <p className="mt-1 font-display text-lg text-ink-100">
                  {measure(item.value, primaryKpi.measurement_unit)}
                </p>
                <p className="mt-1 text-[11px] leading-5 text-ink-500">{item.note}</p>
              </div>
            ))}
          </div>
        </Card>
      )}

      <section>
        <div className="mb-3 flex items-end justify-between gap-3">
          <div>
            <h3 className="font-display text-lg">How it will be implemented</h3>
            <p className="text-xs text-ink-500">Actions, possible leads and expected outputs for each stage.</p>
          </div>
          {phases.length > 0 && (
            <span className="text-xs text-ink-400">
              Proposed schedule · timing to confirm
            </span>
          )}
        </div>
        <p className="mb-3 rounded-lg border border-white/5 bg-base-900/60 px-3 py-2 text-xs leading-5 text-ink-400">
          {plan.timeline_assessment}
        </p>
        <div className="grid gap-3 xl:grid-cols-2">
          {phases.map((phase) => (
            <Card key={phase.phase} className="relative">
              <div className="flex items-start gap-3">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-emerald-500/15 text-sm font-semibold text-emerald-300">
                  {phase.phase}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <h4 className="font-display text-base">{phase.name}</h4>
                    <span className="rounded-full bg-base-800 px-2.5 py-1 text-[11px] text-ink-400">
                      Proposed
                    </span>
                  </div>
                  <p className="mt-3 text-[11px] uppercase tracking-wide text-ink-500">What to do</p>
                  <ul className="mt-1.5 space-y-1.5">
                    {phase.activities.map((activity, index) => (
                      <li key={`${phase.phase}-${index}`} className="flex gap-2 text-sm leading-5 text-ink-300">
                        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                        <span>{itemText(activity)}</span>
                      </li>
                    ))}
                  </ul>
                  <div className="mt-3 grid gap-3 border-t border-white/5 pt-3 sm:grid-cols-2">
                    <div>
                      <p className="text-[11px] uppercase tracking-wide text-ink-500">Suggested lead</p>
                      <p className="mt-1 text-xs leading-5 text-ink-300">
                        {phase.responsible_agencies.slice(0, 2).join(" · ") || "Local programme delivery team"}
                      </p>
                    </div>
                    <div>
                      <p className="text-[11px] uppercase tracking-wide text-ink-500">Expected outcome</p>
                      <p className="mt-1 text-xs leading-5 text-ink-300">
                        {phase.deliverables.map(itemText).join(" ")}
                      </p>
                    </div>
                  </div>
                </div>
              </div>
            </Card>
          ))}
        </div>
      </section>

      <section>
        <Card>
          <div className="flex items-start justify-between gap-3">
            <div>
              <h3 className="font-display text-lg">Estimated budget and deliverables</h3>
              <p className="mt-1 text-xs text-ink-500">
                {plan.funding_breakdown.budget_crore == null
                  ? "No user budget supplied"
                  : `User budget: ${crore(plan.funding_breakdown.budget_crore)}`}
              </p>
            </div>
            <IndianRupee className="h-5 w-5 text-emerald-300" />
          </div>
          <p className="mt-4 font-display text-2xl text-ink-100">
            {crore(plan.funding_breakdown.total_cost_crore)}
          </p>
          <div className="mt-4 space-y-3">
            {plan.funding_breakdown.by_category.map((item) => (
              <div key={item.category}>
                <div className="mb-1 flex justify-between gap-3 text-xs">
                  <span className="capitalize text-ink-300">{item.category}</span>
                  <span className="text-ink-200">
                    {crore(item.cost_crore)} · {item.share_pct.toFixed(0)}%
                  </span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-base-700">
                  <div
                    className="h-full rounded-full bg-emerald-400"
                    style={{ width: `${Math.min(100, Math.max(0, item.share_pct))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
          <p className="mt-4 rounded-lg bg-base-900 px-3 py-2 text-[11px] leading-5 text-ink-400">
            {plan.funding_breakdown.basis}
          </p>
          <div className="mt-4 space-y-2">
            {plan.funding_breakdown.by_intervention.map((item) => (
              <div key={item.intervention_id} className="rounded-lg bg-base-900/70 p-3 text-sm text-ink-300">
                <span className="font-medium text-ink-100">{item.name}</span>
                {item.quantity != null && item.unit ? `: ${item.quantity.toLocaleString("en-IN")} ${item.unit}` : ""}
                <span className="ml-2 text-xs text-ink-500">Estimated allocation {crore(item.cost_crore)}</span>
              </div>
            ))}
          </div>
        </Card>
      </section>
      <section>
        <Card>
          <div className="flex items-start justify-between gap-3">
            <div>
              <h3 className="font-display text-lg">Measures to record</h3>
              <p className="mt-1 text-xs text-ink-500">Record these values during setup, then review them regularly.</p>
            </div>
            <Users2 className="h-5 w-5 text-emerald-300" />
          </div>
          {deliveryKpis.length > 0 ? (
            <div className="mt-4 space-y-2.5">
              {deliveryKpis.map((kpi) => (
                <div key={`${kpi.name}-${kpi.measurement_unit}`} className="rounded-lg bg-base-900/70 p-3">
                  <p className="text-sm font-medium text-ink-200">{kpi.name}</p>
                  <div className="mt-2 grid grid-cols-2 gap-3 text-xs">
                    <div>
                      <p className="text-ink-500">Starting point</p>
                      <p className="mt-0.5 text-ink-300">
                        {kpi.baseline == null ? kpi.baseline_basis : measure(kpi.baseline, kpi.measurement_unit)}
                      </p>
                    </div>
                    <div>
                      <p className="text-ink-500">Planned amount</p>
                      <p className="mt-0.5 text-ink-300">
                        {kpi.target == null ? kpi.basis : measure(kpi.target, kpi.measurement_unit)}
                      </p>
                    </div>
                  </div>
                  <p className="mt-2 text-[11px] text-ink-500">
                    {kpi.measurement_frequency} · {kpi.data_source}
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <p className="mt-4 rounded-lg bg-base-900/70 p-3 text-sm text-ink-400">
              Set the starting values and reporting sources with the local delivery team before rollout.
            </p>
          )}
        </Card>
      </section>

      <details open className="group rounded-xl border border-white/10 bg-base-900/50 px-4 py-3">
        <summary className="cursor-pointer list-none text-sm font-medium text-ink-300">
          Risks and assumptions
        </summary>
        <div className="grid gap-5 border-t border-white/5 pt-4 mt-3 md:grid-cols-2">
          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wide text-ink-400">Resources to confirm</h4>
            <ul className="mt-2 space-y-1.5 text-xs leading-5 text-ink-300">
              {plan.required_resources.slice(0, 10).map((resource, index) => (
                <li key={`${resource.category}-${index}`}>
                  <span className="text-ink-500">{resource.category}: </span>{resource.text}
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wide text-ink-400">Dependencies and local checks</h4>
            <ul className="mt-2 space-y-1.5 text-xs leading-5 text-ink-300">
              {plan.dependencies.slice(0, 8).map((item, index) => <li key={index}>{itemText(item)}</li>)}
              {phases.flatMap((phase) => phase.local_verification).slice(0, 4).map((item, index) => (
                <li key={`check-${index}`}>{itemText(item)}</li>
              ))}
            </ul>
          </div>
          <p className="text-[11px] leading-5 text-ink-500 md:col-span-2">
            {plan.limitations.slice(0, 2).join(" ")}
          </p>
          {risks.length > 0 && (
            <div className="md:col-span-2">
              <div className="flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-signal-amber" />
                <h4 className="text-xs font-semibold uppercase tracking-wide text-ink-400">Important risks and responses</h4>
              </div>
              <div className="mt-2 grid gap-2 md:grid-cols-2">
                {risks.map((risk) => (
                  <div key={`${risk.source}-${risk.risk}`} className="rounded-lg border border-signal-amber/15 bg-signal-amber/5 p-3">
                    <p className="text-sm text-ink-200">{risk.risk}</p>
                    <p className="mt-1 text-xs leading-5 text-ink-400">{risk.mitigation}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
          {data.assumptions.length > 0 && (
            <div className="md:col-span-2">
              <h4 className="text-xs font-semibold uppercase tracking-wide text-ink-400">Assumptions to verify</h4>
              <ul className="mt-2 space-y-1.5 text-xs leading-5 text-ink-300">
                {data.assumptions.slice(0, 5).map((assumption, index) => (
                  <li key={index}>{assumption}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </details>
    </div>
  );
}

export default function PolicyDetail({
  policyId,
  onBack,
}: {
  policyId: string;
  onBack: () => void;
}) {
  const router = useRouter();
  const { setPolicy } = useAppStore();
  const { data, isLoading, isError, error, refetch } = useQuery<PolicyDetailData>({
    queryKey: ["policy-detail", policyId],
    queryFn: async () => (await api.get(`/api/policies/v2/${policyId}/detail`)).data,
  });

  const back = (
    <Button variant="ghost" onClick={onBack} className="mb-4 !px-3">
      <ArrowLeft className="h-4 w-4" /> Back to Policies
    </Button>
  );

  if (isLoading) {
    return (
      <div>
        {back}
        <Skeleton className="h-40 mb-4" />
        <Skeleton className="h-72" />
      </div>
    );
  }

  if (isError || !data || !data.implementation_plan) {
    const detail = (error as any)?.response?.data?.detail;
    return (
      <div>
        {back}
        <ErrorState
          message={typeof detail === "string" ? detail : "Couldn't load this plan's implementation details."}
          onRetry={() => refetch()}
        />
      </div>
    );
  }

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        {back}
        <Button
          variant="outline"
          className="mb-4"
          onClick={() => {
            setPolicy(policyId);
            router.push("/debate");
          }}
        >
          <Users2 className="h-4 w-4" /> Debate this policy
        </Button>
      </div>
      <ImplementationPlanView data={data} />
    </div>
  );
}
