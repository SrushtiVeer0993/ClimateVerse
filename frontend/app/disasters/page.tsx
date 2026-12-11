"use client";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Flame, Droplets, Sun, CloudRain, LoaderCircle, AlertTriangle, Search, ShieldCheck } from "lucide-react";
import AppShell from "@/components/AppShell";
import { Card, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { useAppStore } from "@/lib/store";

const DISASTER_META: Record<string, { label: string; icon: any; color: string }> = {
  flood: { label: "Flood", icon: Droplets, color: "#4cc3f0" },
  heatwave: { label: "Heatwave", icon: Sun, color: "#e8a33d" },
  wildfire: { label: "Wildfire", icon: Flame, color: "#ee6c62" },
  drought: { label: "Drought", icon: CloudRain, color: "#e8a33d" },
};

const RISK_COLOR: Record<string, string> = { High: "#ee6c62", Moderate: "#e8a33d", Low: "#4cb35f" };

export default function DisastersPage() {
  const { cityId, scenarioId, policyId } = useAppStore();
  const [selectedDisaster, setSelectedDisaster] = useState<string | null>(null);
  const [year, setYear] = useState(2040);
  const [severity, setSeverity] = useState(0.5);

  // Step 1: predict which disasters are likely if the current trajectory
  // continues without further intervention — before anything is simulated.
  const { data: prediction, isLoading: predicting, refetch: refetchPrediction } = useQuery({
    queryKey: ["disaster-predict", scenarioId, policyId],
    queryFn: async () => (await api.post("/api/disasters/predict", { scenario_id: scenarioId, policy_id: policyId })).data,
    enabled: !!scenarioId,
  });

  // Step 2: simulate the chosen disaster in detail and get prevention policies.
  const simMutation = useMutation({
    mutationFn: async () => (await api.post("/api/disasters/simulate", {
      city_id: cityId, disaster_type: selectedDisaster, year, severity,
    })).data,
  });
  const data = simMutation.data;

  return (
    <AppShell title="Emergency risks" subtitle="Explore possible floods, heat, fires, and droughts">
      {!scenarioId && (
        <Card className="text-center py-16">
          <p className="text-ink-400">Choose a plan first to explore possible emergency risks.</p>
        </Card>
      )}

      {scenarioId && (
        <>
          <Card className="mb-6">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <Search className="h-4 w-4 text-emerald-400" />
                <p className="text-sm text-ink-300">
                  First, see what could happen by {prediction?.projection_year || "the end of the outlook"} if things stay as they are.
                </p>
              </div>
              <Button variant="outline" onClick={() => refetchPrediction()} disabled={predicting}>
                {predicting ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                Refresh estimates
              </Button>
            </div>

            {predicting && <p className="text-sm text-ink-500">Checking the estimates…</p>}

            {prediction?.risks && (
              <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {prediction.risks.map((r: any) => {
                  const meta = DISASTER_META[r.disaster_type];
                  const Icon = meta.icon;
                  const isSelected = selectedDisaster === r.disaster_type;
                  return (
                    <button
                      key={r.disaster_type}
                      onClick={() => { setSelectedDisaster(r.disaster_type); setYear(prediction.projection_year || 2040); simMutation.reset(); }}
                      className={`text-left rounded-xl border p-4 transition-colors ${isSelected ? "border-emerald-500/50 bg-emerald-500/10" : "border-emerald-500/10 hover:bg-base-800"}`}
                    >
                      <div className="flex items-center justify-between mb-2">
                        <Icon className="h-5 w-5" style={{ color: meta.color }} />
                        <span className="text-xs font-medium" style={{ color: RISK_COLOR[r.risk_level] }}>{r.risk_level}</span>
                      </div>
                      <p className="text-sm font-medium mb-1">{meta.label}</p>
                      <div className="h-1.5 rounded-full bg-base-900 overflow-hidden mb-2">
                        <div className="h-full rounded-full" style={{ width: `${r.risk_score}%`, background: RISK_COLOR[r.risk_level] }} />
                      </div>
                      <p className="text-[11px] text-ink-500 leading-relaxed">{r.reasoning}</p>
                    </button>
                  );
                })}
              </div>
            )}
          </Card>

          {selectedDisaster && (
            <Card className="mb-6">
              <div className="flex items-center justify-between mb-4">
                <p className="text-sm text-ink-300">
                  Explore a possible {DISASTER_META[selectedDisaster].label.toLowerCase()}
                </p>
              </div>
              <div className="grid sm:grid-cols-[1fr_1fr_auto] gap-4 items-end">
                <div>
                  <label className="text-xs text-ink-500 block mb-1">Year</label>
                  <input type="number" min={2026} max={2050} value={year} onChange={(e) => setYear(Number(e.target.value))}
                    className="w-full rounded-lg bg-base-800 border border-emerald-500/15 px-3 py-2 text-sm outline-none focus:border-emerald-500/60" />
                </div>
                <div>
                  <div className="flex justify-between text-xs mb-1">
                    <label className="text-ink-500">How severe?</label>
                    <span className="text-emerald-400">{Math.round(severity * 100)}%</span>
                  </div>
                  <input type="range" min={0.1} max={1} step={0.05} value={severity} onChange={(e) => setSeverity(Number(e.target.value))}
                    className="w-full accent-emerald-500" />
                </div>
                <Button onClick={() => simMutation.mutate()} disabled={simMutation.isPending}>
                  {simMutation.isPending ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <AlertTriangle className="h-4 w-4" />}
                  See possible effects
                </Button>
              </div>
            </Card>
          )}

          {data && (
            <div className="space-y-5">
              <div className="grid sm:grid-cols-3 gap-4">
                <Card className="!p-4">
                  <p className="text-xs text-ink-500 mb-1">People affected</p>
                  <p className="font-display text-2xl stat-tick">{data.affected_population.toLocaleString()}</p>
                </Card>
                <Card className="!p-4">
                  <p className="text-xs text-ink-500 mb-1">Affected buildings</p>
                  <p className="font-display text-2xl stat-tick">{data.affected_buildings.toLocaleString()}</p>
                </Card>
                <Card className="!p-4">
                  <p className="text-xs text-ink-500 mb-1">Estimated cost of damage</p>
                  <p className="font-display text-2xl stat-tick">₹{data.economic_loss_crore} cr</p>
                </Card>
              </div>

              <Card>
                <p className="text-sm text-ink-300 mb-4">What could happen</p>
                <div className="space-y-3">
                  {data.timeline.map((t: string, i: number) => (
                    <div key={i} className="flex items-start gap-3">
                      <div className="h-2 w-2 rounded-full bg-signal-coral mt-1.5 shrink-0" />
                      <p className="text-sm text-ink-300">{t}</p>
                    </div>
                  ))}
                </div>
              </Card>

              <Card className="border border-emerald-500/25">
                <div className="flex items-center gap-2 mb-2">
                  <ShieldCheck className="h-4 w-4 text-emerald-400" />
                  <p className="eyebrow">Ways to reduce the risk</p>
                </div>
                <p className="text-sm text-ink-200 mb-3">{data.ai_recommendation}</p>
                {data.preventive_interventions?.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {data.preventive_interventions.map((k: string) => (
                      <span key={k} className="rounded-full bg-emerald-500/15 text-emerald-300 px-2.5 py-1 text-[11px]">
                        {k.replace(/_/g, " ")}
                      </span>
                    ))}
                  </div>
                )}
              </Card>
            </div>
          )}
        </>
      )}
    </AppShell>
  );
}
