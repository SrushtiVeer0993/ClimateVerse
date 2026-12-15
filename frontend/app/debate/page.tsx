"use client";
import axios from "axios";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { LoaderCircle, MessageSquareText, Users2 } from "lucide-react";
import AppShell from "@/components/AppShell";
import { Card, Button } from "@/components/ui";
import {
  api,
  DebateAgentResult,
  DebateContext,
  DebateResult,
} from "@/lib/api";
import { useAppStore } from "@/lib/store";

// ---------- small presentation helpers ----------

const TARGET_ANSWER: Record<string, string> = {
  yes: "Yes — the modelled result meets the target",
  partly: "Partly — the modelled result closes only part of the gap",
  no: "No — the modelled result does not move toward the target",
  unknown: "Unknown — the model has no numeric target to compare with",
};

const POLICY_CHOICE: Record<string, { label: string; style: string }> = {
  choose: { label: "Choose", style: "border-emerald-500/30 bg-emerald-500/10 text-emerald-200" },
  choose_with_conditions: { label: "Choose with conditions", style: "border-signal-amber/30 bg-signal-amber/10 text-amber-200" },
  do_not_choose: { label: "Do not choose as proposed", style: "border-signal-coral/30 bg-signal-coral/10 text-rose-200" },
  insufficient_evidence: { label: "Not enough evidence to decide", style: "border-ink-500/30 bg-base-800 text-ink-300" },
};

function getDebateErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (error.code === "ECONNABORTED" || error.code === "ETIMEDOUT") {
      return "This policy review took too long. Check your AI service and try again.";
    }
    if (!error.response) {
      return "ClimateVerse couldn't reach its backend. Make sure the backend is running, then try again.";
    }
    return "We couldn't finish reviewing this plan. Please try again.";
  }

  return "Something went wrong while reviewing this plan. Please try again.";
}

function Stage({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <div className="pt-2">
      <p className="eyebrow">{title}</p>
      {subtitle && <p className="text-xs text-ink-500">{subtitle}</p>}
    </div>
  );
}

function AgentCard({ r }: { r: DebateAgentResult }) {
  return (
    <Card className="!p-4">
      <p className="text-sm font-medium mb-3">{r.icon} {r.agent}</p>
      {r.status !== "ok" ? (
        <p className="text-sm text-signal-amber">Assessment unavailable. {r.error?.message || "The specialist's findings were not included in the summary."}</p>
      ) : r.issues?.length ? (
        <div className="space-y-3">
          {r.issues.map((issue, i) => (
            <div key={`${r.agent_key}-${i}`} className="rounded-lg bg-base-800/70 p-3">
              {issue.generated_by === "deterministic" && <p className="mb-1 text-xs text-ink-500">Plan check</p>}
              <p className="text-sm leading-relaxed text-ink-100">{issue.problem} {issue.impact}</p>
              <p className="mt-2 text-sm leading-relaxed text-ink-300"><span className="text-ink-400">Practical step: </span>{issue.suggested_solution}</p>
            </div>
          ))}
        </div>
      ) : r.assessment_text ? (
        <div className="rounded-lg bg-base-800/70 p-3">
          <p className="mb-1 text-xs text-ink-500">Deterministic evidence summary</p>
          <p className="text-sm leading-relaxed text-ink-200">{r.assessment_text}</p>
        </div>
      ) : null}
    </Card>
  );
}

// ---------- page ----------

export default function DebatePage() {
  const { scenarioId, policyId, setPolicy } = useAppStore();
  const [selectedPolicyId, setSelectedPolicyId] = useState<string>(policyId || "");
  const [question, setQuestion] = useState("What problems could each area face when implementing this policy, and should the authority choose it?");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  const { data: policies } = useQuery({
    queryKey: ["policies-for-debate", scenarioId],
    queryFn: async () => (await api.get(`/api/policies/scenario/${scenarioId}`)).data,
    enabled: !!scenarioId,
  });

  const activePolicy = policies?.find((p: any) => p.id === selectedPolicyId);
  const isV2 = activePolicy?.source === "v2";

  // The selected policy's summary and suggested questions.
  const { data: context } = useQuery<DebateContext>({
    queryKey: ["debate-context", selectedPolicyId],
    queryFn: async () => (await api.get(`/api/agents/v2/${selectedPolicyId}/context`)).data,
    enabled: !!selectedPolicyId && isV2,
  });

  const debateMutation = useMutation({
    mutationFn: async (): Promise<{ kind: "v2"; data: DebateResult } | { kind: "legacy"; data: any }> => {
      if (isV2) {
        // Simulate once when needed; reuse the persisted timeline on repeat reviews.
        if (!context?.has_simulation) {
          await api.post(`/api/policies/v2/${selectedPolicyId}/simulate`, { start_year: 2026, num_years: 10 }, { timeout: 60_000 });
        }
        const { data } = await api.post(`/api/agents/v2/${selectedPolicyId}/analyze`, null, {
          params: { topic: question.trim() || undefined },
          timeout: 300_000,
        });
        return { kind: "v2", data: data.debate };
      }
      return {
        kind: "legacy",
        data: (await api.post(
          "/api/debate/run",
          { policy_id: selectedPolicyId, topic: question.trim() || undefined },
          { timeout: 300_000 },
        )).data,
      };
    },
  });

  useEffect(() => {
    if (!debateMutation.isPending) {
      setElapsedSeconds(0);
      return;
    }
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [debateMutation.isPending]);

  const result = debateMutation.data;
  const debate = result?.kind === "v2" ? result.data : null;

  function handleStart() {
    if (!selectedPolicyId) return;
    setPolicy(selectedPolicyId);
    debateMutation.mutate();
  }

  return (
    <AppShell title="Policy implementation review" subtitle="Relevant specialists identify practical problems and suggest actions">
      {/* SELECTED POLICY */}
      <Card className="mb-4">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
          <p className="text-sm text-ink-300">Policy under debate</p>
          <select
            value={selectedPolicyId}
            onChange={(e) => setSelectedPolicyId(e.target.value)}
            className="rounded-xl bg-base-800 border border-emerald-500/15 px-3 py-2 text-sm outline-none focus:border-emerald-500/60 max-w-full"
          >
            <option value="">Select a policy…</option>
            {policies?.map((p: any) => (
              <option key={p.id} value={p.id}>#{p.rank} · {p.name}</option>
            ))}
          </select>
        </div>
        {context ? (
          <div>
            <div className="flex flex-wrap items-center gap-2 mb-1">
              <h3 className="font-display text-xl">{context.policy.name}</h3>
              {context.policy.rank && <span className="rounded-full bg-emerald-500/15 text-emerald-300 text-xs px-2.5 py-1">Rank #{context.policy.rank}</span>}
              {context.policy.approach && <span className="text-xs text-ink-400">{context.policy.approach}</span>}
            </div>
            {context.policy.one_liner && <p className="text-xs text-ink-400 mb-3">{context.policy.one_liner}</p>}
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
              <div><p className="text-ink-500">Budget</p><p className="text-ink-100">{context.policy.budget_text}</p></div>
              <div><p className="text-ink-500">Target</p><p className="text-ink-100">{context.policy.target_text}</p></div>
              <div><p className="text-ink-500">Timeline</p><p className="text-ink-100">{context.policy.timeline_text}</p></div>
              <div><p className="text-ink-500">Estimated cost</p><p className="text-ink-100">{context.policy.cost_text} · {context.policy.budget_status}</p></div>
            </div>
            {context.policy.main_actions.length > 0 && (
              <p className="text-xs text-ink-400 mt-3"><span className="text-ink-500">Main actions: </span>{context.policy.main_actions.join(", ")}</p>
            )}
          </div>
        ) : (
          <p className="text-sm text-ink-500">
            {selectedPolicyId ? (isV2 ? "Loading the policy summary…" : "Choose a policy generated from your requirement to see its summary.") : "Choose a policy above — or click “Debate this” on a policy card."}
          </p>
        )}
        {!policies?.length && scenarioId && (
          <p className="mt-3 text-xs text-signal-amber">No policies yet for this scenario — generate some in Policy Designer first.</p>
        )}
      </Card>

      {/* QUESTION */}
      <Card className="mb-6">
        <p className="text-sm text-ink-300 mb-3">What should the agents debate?</p>
        <div className="flex flex-wrap gap-2 mb-3">
          {(context?.suggested_questions || []).map((q) => (
            <button
              key={q}
              onClick={() => setQuestion(q)}
              className={`rounded-full border px-3 py-1.5 text-xs transition-colors ${question === q ? "border-emerald-500/60 bg-emerald-500/10 text-emerald-300" : "border-emerald-500/15 text-ink-300 hover:bg-base-800"}`}
            >
              {q}
            </button>
          ))}
        </div>
        <div className="relative mb-3">
          <MessageSquareText className="h-4 w-4 text-ink-500 absolute left-3 top-3" />
          <textarea
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about delivery problems, risks, costs, or whether this policy should be chosen."
            rows={2}
            className="w-full rounded-xl bg-base-800 border border-emerald-500/15 pl-9 pr-3 py-2.5 text-sm outline-none focus:border-emerald-500/60 resize-none"
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-ink-500 max-w-xl">
            Only specialists relevant to this policy review its practical risks. Model results are estimates; possible local risks are labelled for verification.
          </p>
          <Button onClick={handleStart} disabled={debateMutation.isPending || !selectedPolicyId}>
            {debateMutation.isPending ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Users2 className="h-4 w-4" />}
            {debateMutation.isPending ? "Agents are debating…" : "Start debate"}
          </Button>
        </div>
        {debateMutation.isPending && (
          <p role="status" aria-live="polite" className="mt-3 text-xs text-ink-400">
            Preparing the evidence-based review · {Math.floor(elapsedSeconds / 60)}:{String(elapsedSeconds % 60).padStart(2, "0")} elapsed.
          </p>
        )}

        {debateMutation.isError && (
          <p className="mt-3 text-xs text-signal-coral">{getDebateErrorMessage(debateMutation.error)}</p>
        )}
      </Card>

      {/* LEGACY (non-v2) POLICIES */}
      {result?.kind === "legacy" && (
        <div className="space-y-3">
          {result.data.messages?.map((m: any, i: number) => (
            <Card key={i} className="!p-4">
              <p className="text-sm font-medium mb-1">{m.agent_name}</p>
              <p className="text-sm text-ink-300">{m.message}</p>
            </Card>
          ))}
        </div>
      )}

      {/* DEBATE */}
      {debate && (
        <div className="space-y-4">
          <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/5 px-4 py-3 text-sm text-ink-200">
            <p className="eyebrow mb-1">Selected policy</p>
            <p className="font-medium">{debate.policy.name}</p>
            <p className="mt-2 text-xs text-ink-400">Review question: {debate.question}</p>
          </div>

          {debate.notes.map((n, i) => (
            <p key={i} className="rounded-lg border border-signal-amber/30 bg-signal-amber/5 px-3 py-2 text-xs text-signal-amber">{n}</p>
          ))}

          <Stage title="Relevant specialists" subtitle={`${debate.ai.agents_responded} of ${debate.ai.agents_selected} completed their review.`} />
          {debate.round_1.filter((r) => r.status !== "ok" || !!r.issues?.length || !!r.assessment_text).map((r) => <AgentCard key={r.agent_key} r={r} />)}

          <Stage title="Summary and recommendation" />
          <Card className="border border-emerald-500/30">
            {debate.synthesis.selection_recommendation && (() => {
              const choice = POLICY_CHOICE[debate.synthesis.selection_recommendation.verdict] || POLICY_CHOICE.insufficient_evidence;
              return (
                <div className={`mb-4 rounded-lg border p-3 ${choice.style}`}>
                  <p className="text-xs uppercase tracking-wide opacity-80">Recommendation</p>
                  <p className="mt-1 font-semibold">{choice.label}</p>
                  <p className="mt-1 text-sm">{debate.synthesis.selection_recommendation.reason.text}</p>
                </div>
              );
            })()}
            <p className="text-sm text-ink-100">{debate.synthesis.direct_answer.text}</p>
            <details className="mt-4 border-t border-emerald-500/10 pt-3">
              <summary className="cursor-pointer text-xs text-ink-500">Target details</summary>
              <p className="mt-2 text-xs text-ink-400">{TARGET_ANSWER[debate.synthesis.addresses_target.answer]}</p>
              {debate.synthesis.addresses_target.text && <p className="mt-1 text-xs text-ink-400">{debate.synthesis.addresses_target.text}</p>}
              {debate.synthesis.recommendation_context && <p className="mt-2 text-xs text-ink-400">{debate.synthesis.recommendation_context}</p>}
              <p className="mt-2 text-xs text-ink-500">Completed in {debate.duration_seconds.toFixed(1)} seconds.</p>
            </details>
          </Card>
        </div>
      )}
    </AppShell>
  );
}
