"use client";
import { useQuery } from "@tanstack/react-query";
import { HeartHandshake, LoaderCircle, RefreshCw } from "lucide-react";
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from "recharts";
import AppShell from "@/components/AppShell";
import { Card, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { useAppStore } from "@/lib/store";

export default function CitizenImpactPage() {
  const { scenarioId, policyId } = useAppStore();

  const { data: activePolicy } = useQuery({
    queryKey: ["policy-detail", policyId],
    queryFn: async () => (await api.get(`/api/policies/${policyId}`)).data,
    enabled: !!policyId,
  });

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ["citizen-analysis", scenarioId, policyId],
    queryFn: async () => (await api.post("/api/citizen/analyze", { scenario_id: scenarioId, policy_id: policyId })).data,
    enabled: !!scenarioId,
  });
  const last = data?.yearly?.[data.yearly.length - 1];

  return (
    <AppShell title="Effects on people" subtitle={activePolicy ? `For plan: ${activePolicy.name}` : "How a plan may affect daily life, health, and public support"}>
      <div className="flex items-center justify-between mb-6">
        <p className="text-sm text-ink-400 max-w-xl">
          Shows estimates of how the selected plan may affect people's lives over time.
          Choose another plan to update these estimates.
        </p>
        <Button variant="outline" onClick={() => refetch()} disabled={isFetching}>
          {isFetching ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
          Refresh
        </Button>
      </div>

      {last && (
        <div className="grid sm:grid-cols-3 lg:grid-cols-6 gap-3 mb-6">
          {[
            ["Public acceptance", `${last.public_acceptance_pct}%`],
            ["Happiness rating", last.happiness_index],
            ["Health rating", last.health_impact_index],
            ["Average travel time", `${last.avg_commute_minutes} min`],
            ["Electricity cost rating", last.electricity_cost_index],
            ["People following the plan", `${last.policy_adoption_pct}%`],
          ].map(([label, value]) => (
            <Card key={label as string} className="!p-3 text-center">
              <p className="text-xs text-ink-500 mb-1">{label}</p>
              <p className="font-display text-xl stat-tick">{value}</p>
            </Card>
          ))}
        </div>
      )}

      {data && (
        <div className="grid lg:grid-cols-2 gap-5">
          <Card>
            <p className="text-sm text-ink-300 mb-4">Public support and use of the plan</p>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={data.yearly}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1c2740" />
                <XAxis dataKey="year" stroke="#6b7994" fontSize={12} />
                <YAxis stroke="#6b7994" fontSize={12} />
                <Tooltip contentStyle={{ background: "#0f1524", border: "1px solid #1c2740", borderRadius: 8 }} />
                <Legend />
                <Line type="monotone" dataKey="public_acceptance_pct" stroke="#4c8ef7" name="Acceptance %" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="policy_adoption_pct" stroke="#4cc3f0" name="Adoption %" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </Card>
          <Card>
            <p className="text-sm text-ink-300 mb-4">Happiness and health ratings</p>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={data.yearly}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1c2740" />
                <XAxis dataKey="year" stroke="#6b7994" fontSize={12} />
                <YAxis stroke="#6b7994" fontSize={12} />
                <Tooltip contentStyle={{ background: "#0f1524", border: "1px solid #1c2740", borderRadius: 8 }} />
                <Legend />
                <Line type="monotone" dataKey="happiness_index" stroke="#e8a33d" name="Happiness" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="health_impact_index" stroke="#ee6c62" name="Health" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </Card>
        </div>
      )}

      {!data && !isLoading && (
        <Card className="text-center py-16">
          <p className="text-ink-400">No scenario selected yet.</p>
        </Card>
      )}
      {isLoading && (
        <Card className="text-center py-16">
          <p className="text-ink-400 flex items-center justify-center gap-2"><LoaderCircle className="h-4 w-4 animate-spin" /> Analyzing…</p>
        </Card>
      )}
    </AppShell>
  );
}
