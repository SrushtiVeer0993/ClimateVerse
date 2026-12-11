"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Send,
  Bot,
  User,
  LoaderCircle,
  Target,
  AlertCircle,
} from "lucide-react";

import AppShell from "@/components/AppShell";
import { Card, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { useAppStore } from "@/lib/store";

interface Msg {
  role: "user" | "assistant";
  text: string;
  parsed?: any;
  sourcePrompt?: string;
}

const SUGGESTIONS = [
  "In Pune, reduce CO2 emissions to 20 million tonnes/year by 2045 with a budget of ₹1,000 crore.",
  "In Pune, reduce AQI to 80 by 2040 with a budget of ₹1,200 crore.",
  "In Pune, increase renewable energy share to 40% by 2040 with a budget of ₹750 crore.",
];

function formatValue(
  value: any,
  fallback = "Not specified"
) {
  if (value === null || value === undefined || value === "") {
    return fallback;
  }

  return String(value);
}

function formatInterventionName(key: string) {
  return key
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function CopilotPage() {
  const router = useRouter();

  const {
    cityId,
    setScenario,
    policyId,
  } = useAppStore();

  const { data: activePolicy } = useQuery({
    queryKey: ["policy-detail", policyId],
    queryFn: async () =>
      (await api.get(`/api/policies/${policyId}`)).data,
    enabled: !!policyId,
  });

  const [messages, setMessages] = useState<Msg[]>([
    {
      role: "assistant",
      text:
        "Hi! I'm the ClimateVerse AI Copilot. Tell me your climate goal. " +
        "You can include a starting value, desired final value and unit, or a budget. " +
        "If you do not have a target, I can compare options using your budget. " +
        "I'll help you compare practical options.",
    },
  ]);

  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  // ============================================================
  // SEND USER MESSAGE TO COPILOT
  // ============================================================

  async function send(text: string) {
    if (!text.trim() || loading) return;

    const cleanText = text.trim();

    setMessages((m) => [
      ...m,
      {
        role: "user",
        text: cleanText,
      },
    ]);

    setInput("");
    setLoading(true);

    try {
      const previousRequirement = [...messages]
        .reverse()
        .find((m) => m.role === "assistant" && m.parsed?.structured_requirement)
        ?.parsed?.structured_requirement;

      // Pune is fixed for now.
      const { data } = await api.post(
        "/api/copilot/analyze",
        {
          message: cleanText,
          city: "Pune",
          context: previousRequirement ?? null,
        }
      );

      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          text: data.reply,
          parsed: data.structured_requirement?.domain ? data : undefined,
          sourcePrompt: cleanText,
        },
      ]);
    } catch (e: any) {
      const detail =
        e?.response?.data?.detail ||
        "Unable to reach the AI service. Please try again.";

      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          text: `AI Copilot error: ${detail}`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  // ============================================================
  // BUILD POLICY (Copilot -> existing Policy Designer)
  //
  // Uses the registry-validated structured_requirement Copilot
  // extracts (domain, indicator, target, budget, deadline, location,
  // requested interventions), then generates policies through the
  // same Policy Engine V2 pipeline used by the Policy Designer.
  // ============================================================

  async function buildPolicyFromRequirement(
    parsed: any,
    sourcePrompt: string
  ) {
    setLoading(true);

    try {
      if (parsed?.needs_clarification) {
        throw new Error(
          "The requirement is incomplete. Please provide the missing information first."
        );
      }

      const requirement = parsed?.structured_requirement;

      if (!requirement?.domain) {
        throw new Error(
          "I couldn't identify a supported climate domain for this request yet."
        );
      }

      console.log("Creating scenario from structured_requirement:", requirement);

      const { data } = await api.post("/api/scenarios/v2", {
        requirement,
        name: sourcePrompt.trim() ? `${sourcePrompt.trim().slice(0, 80)}` : undefined,
      });

      if (!data?.id) {
        throw new Error("Scenario was created but no scenario ID was returned.");
      }

      const generation = await api.post(
        `/api/scenarios/v2/${data.id}/policies/generate-and-save`,
        null,
        { params: { num_candidates: 8 } }
      );

      if (!generation.data?.supported) {
        throw new Error(
          generation.data?.reason ||
            "No feasible policies could be generated for this requirement."
        );
      }

      // Save the scenario ID before navigating so Plan ideas loads the
      // policies generated above for this requirement.
      setScenario(data.id);

      router.push("/policy-designer");
    } catch (e: any) {
      console.error("Build Policy failed:", e);

      const detail =
        e?.response?.data?.detail || e?.message || "Unable to build a policy from this requirement.";

      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          text: `Build Policy error: ${detail}`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  // ============================================================
  // REQUIREMENT UI
  // ============================================================

  function renderParsedRequirement(
    parsed: any,
    sourcePrompt: string
  ) {
    const interventions =
      parsed?.suggested_interventions &&
      typeof parsed.suggested_interventions === "object"
        ? Object.entries(
            parsed.suggested_interventions as Record<
              string,
              number
            >
          )
        : [];

    const unsupported =
      Array.isArray(
        parsed?.unsupported_interventions
      )
        ? parsed.unsupported_interventions
        : Array.isArray(
            parsed?.unsupported_requests
          )
        ? parsed.unsupported_requests
        : [];

    return (
      <div className="mt-3 space-y-2 text-xs">

        {/* AI STATUS */}

        <div className="text-[11px] text-ink-500">
          {parsed.ai_used
            ? "Understood with the local AI model"
            : "Used the built-in climate helper"}
          {!parsed.ai_used && parsed.message ? ` — ${parsed.message}` : ""}
        </div>

        {/* REQUIREMENT VALUES */}

        <div className="grid grid-cols-2 gap-2">

          {/* CITY */}

          <div className="bg-base-900/60 rounded-lg px-2.5 py-2">
            <span className="text-ink-500">
              City
            </span>

            <br />

            <span className="text-ink-200">
              Pune
            </span>
          </div>

          {/* TARGET */}

          <div className="bg-base-900/60 rounded-lg px-2.5 py-2">
            <span className="text-ink-500">
              Target
            </span>

            <br />

            <span className="text-ink-200">
              {parsed.target !== null &&
              parsed.target !== undefined
                ? `${parsed.target} ${parsed.target_unit_label || ""}`
                : "Not specified"}
            </span>
          </div>

          {/* BUDGET */}

          <div className="bg-base-900/60 rounded-lg px-2.5 py-2">
            <span className="text-ink-500">
              Budget
            </span>

            <br />

            <span className="text-ink-200">
              {parsed.budget !== null &&
              parsed.budget !== undefined
                ? `₹${parsed.budget} cr`
                : "Not specified"}
            </span>
          </div>

          {/* DEADLINE */}

          <div className="bg-base-900/60 rounded-lg px-2.5 py-2">
            <span className="text-ink-500">
              Deadline
            </span>

            <br />

            <span className="text-ink-200">
              {formatValue(parsed.deadline)}
            </span>
          </div>

        </div>

        {/* GOAL */}

        <div className="bg-base-900/60 rounded-lg px-2.5 py-2">
          <span className="text-ink-500">
            Goal
          </span>

          <br />

          <span className="text-ink-200">
            {formatValue(parsed.goal)}
          </span>
        </div>

        {/* STRUCTURED REQUIREMENT (registry-validated: domain +
            indicator + optional target, budget, deadline, and interventions —
            what actually flows into the Policy Designer) */}

        {parsed.structured_requirement && (
          <div className="bg-base-900/60 rounded-lg px-2.5 py-2">
            <span className="text-ink-500 block mb-1">
              Structured requirement
            </span>

            <div className="space-y-1 text-ink-300">
              {parsed.structured_requirement.domain && (
                <div>
                  <span className="text-ink-500">Domain:</span>{" "}
                  {formatInterventionName(parsed.structured_requirement.domain)}
                </div>
              )}

              {parsed.structured_requirement.goal?.indicator && (
                <div>
                  <span className="text-ink-500">Indicator:</span>{" "}
                  {formatInterventionName(parsed.structured_requirement.goal.indicator)}
                  {parsed.structured_requirement.goal.action &&
                    ` (${parsed.structured_requirement.goal.action})`}
                </div>
              )}

              {parsed.structured_requirement.goal?.baseline_value != null && (
                <div>
                  <span className="text-ink-500">Starting value:</span>{" "}
                  {parsed.structured_requirement.goal.baseline_value}{" "}
                  {parsed.structured_requirement.goal.target_unit_label || ""}
                  {parsed.structured_requirement.goal.baseline_source === "model_assumption" && " (estimate)"}
                </div>
              )}

              {parsed.structured_requirement.goal?.target_value != null && (
                <div>
                  <span className="text-ink-500">Desired final value:</span>{" "}
                  {parsed.structured_requirement.goal.target_value}{" "}
                  {parsed.structured_requirement.goal.target_unit_label || ""}
                </div>
              )}

              {parsed.structured_requirement.policy_mode === "budget_only" && (
                <div>Budget-only comparison: options are ranked by affordability, cost-effectiveness, and extra benefits.</div>
              )}

              {parsed.structured_requirement.location && (
                <div>
                  <span className="text-ink-500">Location:</span>{" "}
                  {parsed.structured_requirement.location}
                </div>
              )}

              {Array.isArray(parsed.structured_requirement.requested_interventions) &&
                parsed.structured_requirement.requested_interventions.length > 0 && (
                  <div>
                    <span className="text-ink-500">Requested interventions:</span>{" "}
                    {parsed.structured_requirement.requested_interventions
                      .map(formatInterventionName)
                      .join(", ")}
                  </div>
                )}
            </div>
          </div>
        )}

        {/* INTERVENTIONS */}

        {interventions.length > 0 && (
          <div className="bg-base-900/60 rounded-lg px-2.5 py-2.5">

            <span className="text-ink-500 block mb-1.5">
              Interventions derived from your request
            </span>

            <div className="flex flex-wrap gap-1.5">

              {interventions
                .sort(
                  (a, b) =>
                    Number(b[1]) -
                    Number(a[1])
                )
                .map(([key, value]) => (
                  <span
                    key={key}
                    className="rounded-full bg-emerald-500/15 text-emerald-300 px-2.5 py-1 text-[11px]"
                  >
                    {formatInterventionName(key)}
                    {" · "}
                    {value}%
                  </span>
                ))}

            </div>
          </div>
        )}

        {/* UNSUPPORTED REQUEST */}

        {unsupported.length > 0 && (
          <div className="rounded-lg border border-signal-amber/20 bg-signal-amber/5 px-3 py-2.5">

            <div className="flex items-start gap-2">

              <AlertCircle className="h-4 w-4 text-signal-amber shrink-0 mt-0.5" />

              <div>

                <p className="text-signal-amber text-[11px] font-medium mb-1">
                  Unsupported request
                </p>

                <div className="space-y-1 text-ink-400">

                  {unsupported.map(
                    (
                      item: string,
                      index: number
                    ) => (
                      <p key={index}>
                        • {item}
                      </p>
                    )
                  )}

                </div>

              </div>

            </div>

          </div>
        )}

        {/* Build after the user provides a measurable target or budget. */}

        {parsed.structured_requirement?.domain && (
          parsed.ready_to_build ? (

            <Button
              className="w-full mt-2 !py-2 !text-xs"
              onClick={() => buildPolicyFromRequirement(parsed, sourcePrompt)}
              disabled={loading}
            >
              {loading ? (
                <>
                  <LoaderCircle className="h-3.5 w-3.5 animate-spin" />
                  Building policy...
                </>
              ) : (
                "Build Policy"
              )}
            </Button>

          ) : (

            <div className="rounded-lg border border-signal-amber/20 bg-signal-amber/5 px-3 py-2.5">

              <p className="text-signal-amber text-[11px] font-medium">
                Still needed before building:
              </p>

              {Array.isArray(parsed.missing_information) &&
                parsed.missing_information.length > 0 && (
                  <div className="mt-1.5 text-ink-400">
                    {parsed.missing_information.map(
                      (item: string, index: number) => (
                        <p key={index}>• {item}</p>
                      )
                    )}
                  </div>
                )}

              <button
                className="mt-2.5 text-[11px] text-ink-500 underline underline-offset-2 hover:text-ink-300 disabled:opacity-50"
                onClick={() => buildPolicyFromRequirement(parsed, sourcePrompt)}
                disabled={loading}
              >
                Build anyway with default assumptions
              </button>

            </div>

          )
        )}

      </div>
    );
  }

  // ============================================================
  // PAGE
  // ============================================================

  return (
    <AppShell
      title="AI Climate Copilot"
      subtitle="Tell us what you want to improve, your budget, and your deadline"
    >

      {/* ACTIVE POLICY */}

      {activePolicy && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-emerald-500/20 bg-emerald-500/5 px-4 py-2.5 text-xs text-ink-300">

          <Target className="h-3.5 w-3.5 text-emerald-400 shrink-0" />

          Current plan:

          <span className="text-emerald-300 font-medium">
            {activePolicy.name}
          </span>

          — other pages show estimates for this plan.

        </div>
      )}

      <div className="grid lg:grid-cols-[1fr_320px] gap-6">

        {/* CHAT */}

        <Card className="flex flex-col h-[70vh]">

          <div className="flex-1 overflow-y-auto space-y-4 pr-2">

            {messages.map((m, i) => (

              <div
                key={i}
                className={`flex gap-3 ${
                  m.role === "user"
                    ? "flex-row-reverse"
                    : ""
                }`}
              >

                <div
                  className={`h-8 w-8 rounded-full flex items-center justify-center shrink-0 ${
                    m.role === "user"
                      ? "bg-base-800"
                      : "bg-emerald-500/20 text-emerald-300"
                  }`}
                >
                  {m.role === "user" ? (
                    <User className="h-4 w-4" />
                  ) : (
                    <Bot className="h-4 w-4" />
                  )}
                </div>

                <div
                  className={`rounded-2xl px-4 py-3 max-w-[85%] text-sm ${
                    m.role === "user"
                      ? "bg-base-800"
                      : "bg-emerald-500/10 border border-emerald-500/15"
                  }`}
                >

                  <p className="whitespace-pre-wrap">
                    {m.text}
                  </p>

                  {m.parsed &&
                    renderParsedRequirement(
                      m.parsed,
                      m.sourcePrompt || ""
                    )}

                </div>

              </div>

            ))}

            {loading && (
              <div className="flex items-center gap-2 text-ink-500 text-sm">

                <LoaderCircle className="h-4 w-4 animate-spin" />

                Processing...

              </div>
            )}

          </div>

          {/* INPUT */}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              send(input);
            }}
            className="mt-4 flex items-center gap-2 border-t border-emerald-500/10 pt-4"
          >

            <input
              value={input}
              onChange={(e) =>
                setInput(e.target.value)
              }
              disabled={loading}
              placeholder="Describe your climate goal in your own words..."
              className="flex-1 rounded-full bg-base-800 border border-emerald-500/15 px-4 py-2.5 text-sm outline-none focus:border-emerald-500/60 disabled:opacity-50"
            />

            <button
              type="submit"
              disabled={
                loading ||
                !input.trim()
              }
              className="h-10 w-10 rounded-full bg-emerald-500 text-base-950 flex items-center justify-center hover:bg-emerald-400 disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <Send className="h-4 w-4" />
            </button>

          </form>

        </Card>

        {/* SUGGESTIONS */}

        <Card>

          <p className="text-sm text-ink-300 mb-3">
            Need inspiration?
          </p>

          <p className="text-xs text-ink-500 mb-3">
            Each example includes a city, measurable target, budget, and deadline.
          </p>

          <div className="space-y-2">

            {SUGGESTIONS.map((s) => (

              <button
                key={s}
                onClick={() => send(s)}
                disabled={loading}
                className="w-full text-left text-sm rounded-xl bg-base-800/60 hover:bg-base-800 px-3 py-2.5 text-ink-300 disabled:opacity-50"
              >
                {s}
              </button>

            ))}

          </div>

          <div className="mt-6 rounded-xl border border-emerald-500/10 bg-base-900/50 p-3">

            <p className="text-xs text-ink-500 leading-relaxed">
              This tool currently uses Pune. It reads your goal, budget, deadline,
              and requested changes to suggest plans.
            </p>

          </div>

        </Card>

      </div>

    </AppShell>
  );
}
