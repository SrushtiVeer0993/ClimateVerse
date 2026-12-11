"use client";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import AppShell from "@/components/AppShell";
import { Card, Button } from "@/components/ui";
import { Skeleton, ErrorState } from "@/components/Kpi";
import { useAppStore } from "@/lib/store";
import { api } from "@/lib/api";
import { Rocket } from "lucide-react";

export default function DashboardPage() {
  const router = useRouter();
  const { scenarioId } = useAppStore();

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["dashboard", scenarioId],
    queryFn: async () => (await api.get(`/api/dashboard/${scenarioId}`)).data,
    enabled: !!scenarioId,
  });

  return (
    <AppShell title="City overview" subtitle="Explore plans for a cleaner Pune by 2045">
      {isLoading && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-24" />)}
        </div>
      )}

      {isError && <ErrorState message="Couldn't load the dashboard. Is the backend running?" onRetry={() => refetch()} />}

      {data && (
        <>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
            <div>
              <h2 className="font-display text-2xl">{data.scenario?.name}</h2>
              <p className="text-sm text-ink-400">
                Goal: {data.scenario?.goal} · Budget ₹{data.scenario?.budget_crore} crore · {data.scenario?.start_year}–{data.scenario?.end_year}
              </p>
            </div>
            <div>
              <Button onClick={() => router.push("/digital-twin")}>Explore the 3D city <Rocket className="h-4 w-4" /></Button>
            </div>
          </div>

          {!data.policies?.length && (
            <Card className="mb-6 text-center">
              <p className="text-sm text-ink-400 mb-3">No plans have been generated for this scenario yet.</p>
              <Button onClick={() => router.push("/policy-designer")}>Explore Plan Ideas</Button>
            </Card>
          )}

          {data.policies?.length > 0 && (
            <Card>
              <p className="text-sm text-ink-300 mb-4">Plans, from highest rated to lowest</p>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-ink-500 border-b border-emerald-500/10">
                      <th className="py-2 pr-4">Place</th>
                      <th className="py-2 pr-4">Policy</th>
                      <th className="py-2 pr-4">Cost (₹cr)</th>
                      <th className="py-2 pr-4">Pollution cut</th>
                      <th className="py-2 pr-4">Rating</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.policies.map((p: any) => (
                      <tr key={p.id} className="border-b border-emerald-500/5">
                        <td className="py-2 pr-4">#{p.rank}</td>
                        <td className="py-2 pr-4">{p.name}</td>
                        <td className="py-2 pr-4">{p.cost_crore}</td>
                        <td className="py-2 pr-4">{p.co2_reduction_pct}%</td>
                        <td className="py-2 pr-4 text-emerald-400">{p.score}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </>
      )}
    </AppShell>
  );
}
