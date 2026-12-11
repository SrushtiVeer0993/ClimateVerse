"use client";
import { useQuery } from "@tanstack/react-query";
import { LineChart as LineIcon, LoaderCircle, RefreshCw } from "lucide-react";
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from "recharts";
import AppShell from "@/components/AppShell";
import { Card, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { useAppStore } from "@/lib/store";

export default function EconomyPage() {
  const { scenarioId, policyId } = useAppStore();

  const { data: activePolicy } = useQuery({
    queryKey: ["policy-detail", policyId],
    queryFn: async () => (await api.get(`/api/policies/${policyId}`)).data,
    enabled: !!policyId,
  });

  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ["economy-analysis", scenarioId, policyId],
    queryFn: async () => (await api.post("/api/economy/analyze", { scenario_id: scenarioId, policy_id: policyId })).data,
    enabled: !!scenarioId,
  });

  return (
    <AppShell title="Costs and economy" subtitle={activePolicy ? `For plan: ${activePolicy.name}` : "Estimated costs, income, and time to earn costs back"}>
      <div className="flex items-center justify-between mb-6">
        <p className="text-sm text-ink-400 max-w-xl">
          Projects economic outcomes of the currently selected policy's interventions over the
          full scenario timeline — switching policies elsewhere updates this automatically.
        </p>
        <Button variant="outline" onClick={() => refetch()} disabled={isFetching}>
          {isFetching ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
          Refresh
        </Button>
      </div>

      {data && (
        <>
          <div className="grid sm:grid-cols-3 gap-4 mb-6">
            <Card className="!p-4">
              <p className="text-xs text-ink-500 mb-1">Economy size in the last year</p>
              <p className="font-display text-2xl stat-tick">${data.final_gdp_billion_usd}B</p>
            </Card>
            <Card className="!p-4">
              <p className="text-xs text-ink-500 mb-1">Total cost</p>
              <p className="font-display text-2xl stat-tick">₹{data.total_cost_crore} cr</p>
            </Card>
            <Card className="!p-4">
              <p className="text-xs text-ink-500 mb-1">Time to earn back the cost</p>
              <p className="font-display text-2xl stat-tick">{data.payback_years} yrs</p>
            </Card>
          </div>

          <div className="grid lg:grid-cols-2 gap-5">
            <Card>
              <p className="text-sm text-ink-300 mb-4">How the economy may change</p>
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={data.yearly}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1c2740" />
                  <XAxis dataKey="year" stroke="#6b7994" fontSize={12} />
                  <YAxis stroke="#6b7994" fontSize={12} />
                  <Tooltip contentStyle={{ background: "#0f1524", border: "1px solid #1c2740", borderRadius: 8 }} />
                  <Line type="monotone" dataKey="gdp_billion_usd" stroke="#4c8ef7" name="GDP ($B)" dot={false} strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </Card>
            <Card>
              <p className="text-sm text-ink-300 mb-4">Value gained compared with cost</p>
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={data.yearly}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1c2740" />
                  <XAxis dataKey="year" stroke="#6b7994" fontSize={12} />
                  <YAxis stroke="#6b7994" fontSize={12} />
                  <Tooltip contentStyle={{ background: "#0f1524", border: "1px solid #1c2740", borderRadius: 8 }} />
                  <Line type="monotone" dataKey="roi_pct" stroke="#4cc3f0" name="ROI %" dot={false} strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </Card>
            <Card>
              <p className="text-sm text-ink-300 mb-4">Income and taxes (₹ crore)</p>
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={data.yearly}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1c2740" />
                  <XAxis dataKey="year" stroke="#6b7994" fontSize={12} />
                  <YAxis stroke="#6b7994" fontSize={12} />
                  <Tooltip contentStyle={{ background: "#0f1524", border: "1px solid #1c2740", borderRadius: 8 }} />
                  <Legend />
                  <Line type="monotone" dataKey="revenue_crore" stroke="#4c8ef7" name="Revenue" dot={false} strokeWidth={2} />
                  <Line type="monotone" dataKey="tax_crore" stroke="#e8a33d" name="Tax" dot={false} strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </Card>
            <Card>
              <p className="text-sm text-ink-300 mb-4">Spending each year (₹ crore)</p>
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={data.yearly}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1c2740" />
                  <XAxis dataKey="year" stroke="#6b7994" fontSize={12} />
                  <YAxis stroke="#6b7994" fontSize={12} />
                  <Tooltip contentStyle={{ background: "#0f1524", border: "1px solid #1c2740", borderRadius: 8 }} />
                  <Line type="monotone" dataKey="investment_crore" stroke="#ee6c62" name="Investment" dot={false} strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </Card>
          </div>
        </>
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
