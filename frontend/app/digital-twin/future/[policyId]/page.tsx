"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Building2,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Footprints,
  Layers3,
  LoaderCircle,
  LocateFixed,
  Map as MapIcon,
  Pause,
  Play,
  RotateCcw,
  Wallet,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import type { City, Policy } from "@/lib/api";
import type { CityGeography } from "@/lib/geography";
import {
  comparePolicyImpactsAtYear,
  derivePolicyVisualEffects,
  futureCityMilestones,
  policyImpactAtYear,
} from "@/lib/futureCity";
import {
  buildPolicyVisualLayers,
  policyLayerSceneNote,
} from "@/lib/policyVisualLayers";
import type { PolicyImpactResult, PolicyImpactValue, PolicyVisualEffectType } from "@/lib/policyImpact";
import type { FutureCameraActions, FutureCameraFocus } from "@/components/DigitalTwinScene";
import { useAppStore } from "@/lib/store";
import {
  getPolicyTimelineTarget,
  PLAYBACK_SPEEDS,
  usePolicyTimeline,
  type PlaybackSpeed,
} from "@/lib/usePolicyTimeline";

const DigitalTwinScene = dynamic(() => import("@/components/DigitalTwinScene"), { ssr: false });

function formatNumber(value: number, precision = 2) {
  return value.toLocaleString(undefined, { maximumFractionDigits: precision });
}

function formatChange(metric: PolicyImpactValue) {
  const amount = formatNumber(Math.abs(metric.delta), 4);
  return `${metric.delta > 0 ? "+" : metric.delta < 0 ? "−" : ""}${amount} ${metric.unit}`;
}

function formatYear(year: number) {
  const nearestYear = Math.round(year);
  if (Math.abs(year - nearestYear) < 1e-6) return String(nearestYear);
  const precision = Math.abs(year * 10 - Math.round(year * 10)) < 1e-6 ? 1 : 2;
  return year.toFixed(precision);
}

function formatPercentChange(metric: PolicyImpactValue) {
  if (!Number.isFinite(metric.baseline) || metric.baseline === 0) return null;
  const percent = metric.delta / Math.abs(metric.baseline) * 100;
  const magnitude = Math.abs(percent);
  const rounded = magnitude < 0.01 && magnitude > 0
    ? "<0.01"
    : formatNumber(magnitude, 2);
  return `${percent > 0 ? "+" : percent < 0 ? "−" : ""}${rounded}%`;
}

function directionLabel(direction: string) {
  if (direction === "higher_is_better") return "Higher is better";
  if (direction === "lower_is_better") return "Lower is better";
  return "Direction not specified";
}

function parsePlaybackSpeed(value: string): PlaybackSpeed | null {
  switch (value) {
    case "0.5": return 0.5;
    case "1": return 1;
    case "2": return 2;
    case "4": return 4;
    default: return null;
  }
}

export default function FuturePolicyTwinPage() {
  const params = useParams<{ policyId: string }>();
  const policyId = params.policyId;
  const router = useRouter();
  const { cityId, setCity, setPolicy, setYear } = useAppStore();
  const [disabledEffectTypes, setDisabledEffectTypes] = useState<Set<PolicyVisualEffectType>>(() => new Set());
  const [comparisonPolicyId, setComparisonPolicyId] = useState("");
  const [cameraActions, setCameraActions] = useState<FutureCameraActions | null>(null);
  const [basemapAvailable, setBasemapAvailable] = useState<boolean | null>(null);
  const setCameraActionsFromScene = useCallback((actions: FutureCameraActions | null) => {
    setCameraActions(actions);
  }, []);

  const citiesQuery = useQuery({
    queryKey: ["cities"],
    queryFn: async () => (await api.get<City[]>("/api/cities")).data,
    enabled: !cityId,
    staleTime: 5 * 60 * 1000,
  });
  const resolvedCityId = cityId ?? citiesQuery.data?.find(
    (city) => city.name.trim().toLowerCase() === "pune",
  )?.id ?? citiesQuery.data?.[0]?.id ?? null;
  const geographyQuery = useQuery({
    queryKey: ["digital-twin-geography", resolvedCityId],
    queryFn: async () => (await api.get<CityGeography>(
      `/api/digital-twin/${resolvedCityId}/geography`,
    )).data,
    enabled: !!resolvedCityId,
    staleTime: 30 * 1000,
    retry: 1,
  });
  const impactQuery = useQuery({
    queryKey: ["digital-twin-policy-impact", resolvedCityId, policyId],
    queryFn: async () => (await api.get<PolicyImpactResult>(
      `/api/digital-twin/${resolvedCityId}/policy-impact`,
      { params: { policy_id: policyId } },
    )).data,
    enabled: !!resolvedCityId && !!policyId,
    staleTime: 60 * 1000,
  });
  const policyQuery = useQuery({
    queryKey: ["digital-twin-policy", policyId],
    queryFn: async () => (await api.get<Policy>(`/api/policies/${policyId}`)).data,
    enabled: !!policyId,
    staleTime: 60 * 1000,
  });
  const scenarioId = policyQuery.data?.scenario_id;
  const scenarioPoliciesQuery = useQuery({
    queryKey: ["digital-twin-scenario-policies", scenarioId],
    queryFn: async () => (await api.get<Policy[]>(`/api/policies/scenario/${scenarioId}`)).data,
    enabled: !!scenarioId,
    staleTime: 60 * 1000,
  });

  const impact = impactQuery.data;
  const startYear = impact?.start_year ?? 2026;
  const endYear = impact?.end_year ?? startYear;
  const playbackTargetYear = getPolicyTimelineTarget(startYear, endYear, impact?.deadline ?? null);
  // Open on a representative rollout year so transport policies have a visible
  // city-scene preview immediately; users can still reset to the baseline year.
  const previewYear = Math.round((startYear + playbackTargetYear) / 2);
  const timeline = usePolicyTimeline(startYear, playbackTargetYear, policyId, previewYear);
  const {
    year: selectedYear,
    playing,
    speed: playbackSpeed,
    setSpeed: setPlaybackSpeed,
    selectYear,
    pause: pauseTimeline,
    reset: resetTimeline,
    togglePlayback,
    previousYear,
    nextYear,
    progress: timelineProgress,
  } = timeline;
  const yearData = impact ? policyImpactAtYear(impact, selectedYear) : null;
  const indicators = Object.values(yearData?.indicators ?? {});
  const policyEffectSet = useMemo(
    () => impact ? derivePolicyVisualEffects(impact, selectedYear) : null,
    [impact, selectedYear],
  );
  const policyVisualLayers = useMemo(
    () => buildPolicyVisualLayers(policyEffectSet),
    [policyEffectSet],
  );
  const activePolicyEffectSet = useMemo(
    () => policyEffectSet ? {
      ...policyEffectSet,
      effects: policyEffectSet.effects.filter((effect) => !disabledEffectTypes.has(effect.visualEffectType)),
      implementation: policyEffectSet.implementation.filter((item) => policyEffectSet.effects.some(
        (effect) => effect.sourceInterventionId === item.intervention_id
          && !disabledEffectTypes.has(effect.visualEffectType),
      )),
    } : null,
    [disabledEffectTypes, policyEffectSet],
  );
  const cameraFocusOptions = useMemo(() => {
    const interventionIds = new Set(
      activePolicyEffectSet?.implementation.map((item) => item.intervention_id) ?? [],
    );
    const options: { value: FutureCameraFocus; label: string }[] = [];
    if (interventionIds.has("solar_expansion")) options.push({ value: "solar", label: "Solar installation" });
    if (interventionIds.has("urban_tree_planting")
      || interventionIds.has("reforestation")
      || interventionIds.has("habitat_restoration")
      || interventionIds.has("tree_plantation")) {
      options.push({ value: "tree", label: "Tree planting" });
    }
    if (interventionIds.has("public_transport")) options.push({ value: "transport", label: "Public transport" });
    if (interventionIds.has("ev_adoption")) options.push({ value: "ev", label: "EV charging" });
    return options;
  }, [activePolicyEffectSet]);
  const activePolicyVisualLayers = useMemo(
    () => buildPolicyVisualLayers(activePolicyEffectSet),
    [activePolicyEffectSet],
  );
  const milestones = useMemo(
    () => futureCityMilestones(startYear, impact?.deadline ?? null, playbackTargetYear),
    [startYear, impact?.deadline, playbackTargetYear],
  );
  const comparisonCandidates = (scenarioPoliciesQuery.data ?? []).filter((policy) => policy.id !== policyId);
  const comparisonImpactQuery = useQuery({
    queryKey: ["digital-twin-policy-impact-comparison", resolvedCityId, comparisonPolicyId],
    queryFn: async () => (await api.get<PolicyImpactResult>(
      `/api/digital-twin/${resolvedCityId}/policy-impact`,
      { params: { policy_id: comparisonPolicyId } },
    )).data,
    enabled: !!resolvedCityId && !!comparisonPolicyId,
    staleTime: 60 * 1000,
  });
  const comparisonImpact = comparisonImpactQuery.data;
  const comparisonYearData = comparisonImpact
    ? policyImpactAtYear(comparisonImpact, selectedYear)
    : null;
  const comparisonResult = useMemo(
    () => impact && comparisonImpact
      ? comparePolicyImpactsAtYear(impact, comparisonImpact, selectedYear)
      : null,
    [comparisonImpact, impact, selectedYear],
  );
  const comparisonEffectSet = useMemo(
    () => comparisonImpact
      ? derivePolicyVisualEffects(comparisonImpact, selectedYear)
      : null,
    [comparisonImpact, selectedYear],
  );
  const comparisonLayers = useMemo(
    () => buildPolicyVisualLayers(comparisonEffectSet),
    [comparisonEffectSet],
  );

  useEffect(() => {
    setPolicy(policyId);
    setDisabledEffectTypes(new Set());
    setComparisonPolicyId("");
  }, [policyId, setPolicy]);

  useEffect(() => {
    if (!cityId && resolvedCityId) setCity(resolvedCityId);
  }, [cityId, resolvedCityId, setCity]);

  useEffect(() => {
    setYear(selectedYear);
  }, [selectedYear, setYear]);

  const yearIndicators = useMemo(
    () => indicators.slice().sort((left, right) => Number(right.changed) - Number(left.changed)),
    [indicators],
  );

  function exitSimulation() {
    pauseTimeline();
    router.push("/policy-designer");
  }

  function toggleEffectLayer(effectType: PolicyVisualEffectType) {
    setDisabledEffectTypes((current) => {
      const next = new Set(current);
      if (next.has(effectType)) next.delete(effectType);
      else next.add(effectType);
      return next;
    });
  }

  if ((!resolvedCityId && citiesQuery.isLoading) || geographyQuery.isLoading || impactQuery.isLoading) {
    return (
      <main className="fixed inset-0 z-[60] grid place-items-center bg-base-950 text-ink-200">
        <div className="flex items-center gap-3 text-sm" role="status">
          <LoaderCircle className="h-5 w-5 animate-spin text-emerald-300" />
          Loading policy simulation and geographic data…
        </div>
      </main>
    );
  }

  if (citiesQuery.isError || !resolvedCityId || geographyQuery.isError || impactQuery.isError || !impact || !geographyQuery.data) {
    return (
      <main className="fixed inset-0 z-[60] grid place-items-center bg-base-950 p-6 text-ink-200">
        <section className="max-w-lg rounded-2xl border border-white/10 bg-base-900 p-6">
          <h1 className="text-xl font-semibold">Future simulation unavailable</h1>
          <p className="mt-2 text-sm text-ink-400">
            {citiesQuery.isError || !resolvedCityId
              ? "A city could not be resolved for this policy."
              : impactQuery.isError
              ? "The selected policy could not be simulated for this city."
              : geographyQuery.isError
                ? "The city geography could not be loaded."
                : "No policy simulation data was returned."}
          </p>
          <Button className="mt-5" variant="outline" onClick={exitSimulation}>
            <ArrowLeft className="h-4 w-4" /> Back to policies
          </Button>
        </section>
      </main>
    );
  }

  return (
    <main className="fixed inset-0 z-[60] overflow-hidden bg-[#071015] text-ink-100">
      <div className="absolute inset-0">
        <DigitalTwinScene
          data={geographyQuery.data}
          year={selectedYear}
          impactLines={[]}
          policyEffectSet={activePolicyEffectSet}
          onBasemapStatus={setBasemapAvailable}
          onCameraActions={setCameraActionsFromScene}
          showImpactHud={false}
        />
      </div>
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_36%,rgba(3,8,12,0.5)_100%)]" />

      <header className="absolute inset-x-0 top-0 z-10 flex items-start justify-between gap-4 border-b border-white/10 bg-[#071015]/85 px-4 py-3 backdrop-blur-xl md:px-7">
        <div className="flex min-w-0 items-start gap-3">
          <Button
            variant="outline"
            className="pointer-events-auto shrink-0"
            onClick={exitSimulation}
            aria-label="Back to policies"
          >
            <ArrowLeft className="h-4 w-4" /><span className="hidden sm:inline">Policies</span>
          </Button>
          <div className="min-w-0">
            <p className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-emerald-300">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-300" /> ClimateVerse · Future city
            </p>
            <h1 className="mt-1 truncate font-display text-lg font-semibold md:text-2xl">
              {impact.policy_name}
            </h1>
            <p className="mt-0.5 line-clamp-1 max-w-2xl text-xs text-ink-400">
              {impact.policy_description || "Policy-specific city simulation"}
            </p>
          </div>
        </div>
        <div className="hidden shrink-0 items-center gap-2 sm:flex">
          <span className="rounded-full border border-emerald-300/20 bg-emerald-300/10 px-3 py-1.5 text-xs text-emerald-200">
            {impact.source === "legacy_simulation" ? "ClimateVerse simulation" : "Simulation v2"}
          </span>
          <span className="rounded-full border border-white/10 bg-black/20 px-3 py-1.5 text-xs text-ink-300">
            {geographyQuery.data.city.name} · modeled outlook
          </span>
        </div>
      </header>

      <div className="absolute left-4 top-[104px] z-20 flex flex-wrap items-center gap-2 md:left-[calc(50%-20px)] md:-translate-x-1/2">
        <button
          className="rounded-xl border border-white/15 bg-[#0b151c]/85 p-2.5 text-ink-200 shadow-lg backdrop-blur hover:bg-[#14232b] focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-300"
          aria-label="City overview"
          title="City overview"
          onClick={() => cameraActions?.overview()}
        ><MapIcon className="h-4 w-4" /></button>
        <button
          className="rounded-xl border border-white/15 bg-[#0b151c]/85 p-2.5 text-ink-200 shadow-lg backdrop-blur hover:bg-[#14232b] focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-300"
          aria-label="District view"
          title="District view"
          onClick={() => cameraActions?.district()}
        ><Building2 className="h-4 w-4" /></button>
        <button
          className="rounded-xl border border-white/15 bg-[#0b151c]/85 p-2.5 text-ink-200 shadow-lg backdrop-blur hover:bg-[#14232b] focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-300"
          aria-label="Street view"
          title="Street view"
          onClick={() => cameraActions?.street()}
        ><Footprints className="h-4 w-4" /></button>
        <button
          className="rounded-xl border border-white/15 bg-[#0b151c]/85 p-2.5 text-ink-200 shadow-lg backdrop-blur hover:bg-[#14232b] focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-300"
          aria-label="Zoom in"
          onClick={() => cameraActions?.zoomIn()}
        ><ZoomIn className="h-4 w-4" /></button>
        <button
          className="rounded-xl border border-white/15 bg-[#0b151c]/85 p-2.5 text-ink-200 shadow-lg backdrop-blur hover:bg-[#14232b] focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-300"
          aria-label="Zoom out"
          onClick={() => cameraActions?.zoomOut()}
        ><ZoomOut className="h-4 w-4" /></button>
        <button
          className="rounded-xl border border-white/15 bg-[#0b151c]/85 p-2.5 text-ink-200 shadow-lg backdrop-blur hover:bg-[#14232b] focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-300"
          aria-label="Reset camera"
          onClick={() => cameraActions?.reset()}
        ><RotateCcw className="h-4 w-4" /></button>
        {cameraFocusOptions.length > 0 && (
          <label className="flex items-center gap-1 rounded-xl border border-white/15 bg-[#0b151c]/85 px-2 py-1.5 text-ink-200 shadow-lg backdrop-blur">
            <LocateFixed className="h-4 w-4 text-emerald-300" />
            <select
              aria-label="Focus intervention"
              defaultValue=""
              className="max-w-36 bg-transparent text-xs text-ink-100 outline-none"
              onChange={(event) => {
                const value = event.target.value as FutureCameraFocus;
                if (value) cameraActions?.focus(value);
                event.target.value = "";
              }}
            >
              <option value="">Focus…</option>
              {cameraFocusOptions.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </label>
        )}
      </div>

      {!geographyQuery.data.sources.osm.available && (
        <div className="absolute left-4 top-[250px] z-10 max-w-64 rounded-xl border border-amber-300/30 bg-[#0b151c]/95 p-3 text-xs text-amber-100 shadow-xl md:left-7">
          <p className="font-semibold">City feature data is unavailable</p>
          <p className="mt-1 leading-relaxed text-amber-100/75">
            Real mapped buildings and roads could not be loaded. City-wide modeled outcomes remain available in the inspection panel and are not assigned to individual locations.
          </p>
          <button
            className="mt-2 rounded-md border border-amber-200/25 px-2 py-1 text-[11px] hover:bg-white/10 disabled:opacity-50"
            disabled={geographyQuery.isFetching}
            onClick={() => geographyQuery.refetch()}
          >{geographyQuery.isFetching ? "Retrying map data…" : "Retry map data"}</button>
        </div>
      )}

      <div className="absolute bottom-[132px] left-4 z-10 text-[9px] text-white/65 drop-shadow md:left-7">
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer" className="underline">{geographyQuery.data.sources.osm.attribution}</a>
      </div>

      <aside className="absolute right-4 top-[98px] z-10 max-h-[calc(100vh-270px)] w-[min(360px,calc(100vw-2rem))] overflow-auto rounded-2xl border border-white/10 bg-[#0b151c]/90 p-4 shadow-2xl backdrop-blur-xl md:right-7 md:top-[104px]">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-ink-500">Simulation year</p>
            <p className="mt-0.5 font-display text-4xl font-semibold tabular-nums text-white">{formatYear(selectedYear)}</p>
          </div>
          <div className="rounded-xl border border-emerald-300/20 bg-emerald-300/10 p-3 text-emerald-200">
            <CalendarDays className="h-5 w-5" />
          </div>
        </div>
        <div className="mt-4 grid grid-cols-2 gap-2">
          <div className="rounded-xl bg-white/[0.04] p-3">
            <p className="text-[10px] uppercase tracking-wide text-ink-500">Policy budget</p>
            <p className="mt-1 flex items-center gap-1.5 text-sm font-medium text-ink-100">
              <Wallet className="h-3.5 w-3.5 text-emerald-300" />
              {impact.budget_crore == null ? "Not specified" : `₹${formatNumber(impact.budget_crore)} Cr`}
            </p>
          </div>
          <div className="rounded-xl bg-white/[0.04] p-3">
            <p className="text-[10px] uppercase tracking-wide text-ink-500">Target deadline</p>
            <p className="mt-1 text-sm font-medium text-ink-100">{impact.deadline ?? "Not specified"}</p>
          </div>
        </div>
        <div className="mt-3 space-y-1.5">
          {yearIndicators.slice(0, 2).map((metric) => (
            <div key={metric.id} className="flex items-center justify-between gap-2 rounded-lg bg-white/[0.04] px-2.5 py-2 text-[11px]">
              <span className="truncate text-ink-300">{metric.name}</span>
              <span className="shrink-0 font-medium" style={{ color: metric.color }}>{formatChange(metric)}</span>
            </div>
          ))}
        </div>
        <details className="mt-3 border-t border-white/10 pt-2">
          <summary className="cursor-pointer text-xs font-medium text-emerald-200">More impacts and policy details</summary>
        {impact.policy_cost_crore != null && (
          <p className="mt-2 text-[11px] text-ink-500">
            Estimated policy cost: ₹{formatNumber(impact.policy_cost_crore)} crore
          </p>
        )}

        <div className="mt-5 border-t border-white/10 pt-4">
          {yearData?.implementation.length ? (
            <section className="mb-4 rounded-xl border border-emerald-300/10 bg-emerald-300/[0.04] p-3">
              <h2 className="text-xs font-semibold text-emerald-100">Implementation by {formatYear(selectedYear)}</h2>
              <div className="mt-2 space-y-2">
                {yearData.implementation.map((item) => {
                  const definition = impact.visualization.interventions.find((entry) => entry.id === item.intervention_id);
                  return (
                    <div key={item.intervention_id} className="text-[11px]">
                      <div className="flex justify-between gap-2 text-ink-300">
                        <span>{definition?.name ?? item.intervention_id}</span>
                        <span className="tabular-nums">{formatNumber(item.cumulative_quantity)} / {formatNumber(item.planned_quantity)} {item.unit}</span>
                      </div>
                      <p className="mt-0.5 text-[10px] text-ink-500">+{formatNumber(item.annual_quantity)} {item.unit} this year</p>
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">Baseline vs projected</h2>
            <span className="text-[10px] text-ink-500">modeled · {impact.source === "legacy_simulation" ? "legacy" : "V2"}</span>
          </div>
          {yearData?.interpolatedFrom && Object.keys(yearData.indicators).length > 0 && (
            <p className="mb-2 rounded-lg border border-sky-300/10 bg-sky-300/[0.04] p-2 text-[10px] leading-relaxed text-sky-100/70">
              Values at {formatYear(selectedYear)} are linearly interpolated from annual outputs for {yearData.interpolatedFrom.startYear} and {yearData.interpolatedFrom.endYear}; no values are extrapolated.
            </p>
          )}
          {yearIndicators.length ? (
            <div className="space-y-2.5">
              {yearIndicators.slice(0, 6).map((metric) => (
                <div key={metric.id} className="rounded-xl bg-white/[0.04] p-3">
                  <div className="flex items-start justify-between gap-3">
                    <span className="text-xs text-ink-300">{metric.name}</span>
                    <span className="shrink-0 text-right text-xs font-medium" style={{ color: metric.color }}>
                      <span className="block">{formatChange(metric)}</span>
                      <span className="block text-[10px] opacity-75">{formatPercentChange(metric) ?? "relative change n/a"}</span>
                    </span>
                  </div>
                  <p className="mt-1.5 text-[11px] text-ink-500">
                    {formatNumber(metric.baseline, 3)} {metric.unit}
                    <span className="mx-1.5 text-ink-600">→</span>
                    <span className="text-ink-300">{formatNumber(metric.projected, 3)} {metric.unit}</span>
                  </p>
                  <p className="mt-1 text-[10px] text-ink-500">
                    {directionLabel(metric.direction)} · {metric.domain} · modeled
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <p className="rounded-xl bg-white/[0.04] p-3 text-xs leading-relaxed text-ink-400">
              No measurable difference from baseline is available for this policy in {formatYear(selectedYear)}.
              No visual effect is inferred for this year.
            </p>
          )}
        </div>

        <div className="mt-5 border-t border-white/10 pt-4">
          <div className="mb-3 flex items-center gap-2">
            <Layers3 className="h-4 w-4 text-emerald-300" />
            <h2 className="text-sm font-semibold">Modeled impact layers</h2>
          </div>
          {policyVisualLayers.length ? (
            <div className="space-y-2">
              {policyVisualLayers.map((layer) => {
                const disabled = disabledEffectTypes.has(layer.id);
                const hasAnnualData = layer.effects.some((effect) => effect.status === "supported");
                const implementationValues = yearData?.implementation.filter((item) => layer.effects.some(
                  (effect) => effect.sourceInterventionId === item.intervention_id,
                )) ?? [];
                const buildoutProgress = implementationValues.length
                  ? implementationValues.reduce((total, item) => total + (item.planned_quantity > 0
                    ? item.cumulative_quantity / item.planned_quantity
                    : 0), 0) / implementationValues.length
                  : null;
                return (
                  <div key={layer.id} className="rounded-lg bg-white/[0.04] px-3 py-2 text-xs">
                    <label className="flex cursor-pointer items-center gap-2">
                      <input
                        type="checkbox"
                        checked={!disabled}
                        disabled={!hasAnnualData}
                        onChange={() => toggleEffectLayer(layer.id)}
                        aria-label={`Show ${layer.displayLabel} layer`}
                        className="accent-emerald-400"
                      />
                      <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: layer.color }} />
                      <span className="text-ink-200">{layer.displayLabel}</span>
                      <span className="ml-auto text-[10px] text-ink-500">
                        {buildoutProgress === null
                          ? "indicator only"
                          : `${Math.round(buildoutProgress * 100)}% of planned buildout`}
                      </span>
                    </label>
                    <div className="mt-2 space-y-1 border-t border-white/5 pt-2">
                      {layer.effects.map((effect) => {
                        const hasValues = effect.baselineValue !== null
                          && effect.selectedYearValue !== null
                          && effect.difference !== null;
                        return (
                          <div key={effect.id} className="text-[10px] leading-relaxed text-ink-400">
                            <span className="text-ink-300">{effect.sourceInterventionId} · {effect.relatedIndicatorId}</span>
                            {hasValues
                                ? `: ${formatNumber(effect.baselineValue, 3)} → ${formatNumber(effect.selectedYearValue, 3)} ${effect.unit} (Δ ${effect.difference !== null && effect.difference > 0 ? "+" : ""}${formatNumber(effect.difference ?? 0, 4)}; ${effect.effectDirection}; ${directionLabel(effect.indicatorDirection)})`
                              : `: ${effect.statusNote}`}
                              {hasValues && effect.valueResolution === "linear_interpolation"
                                ? " · interpolated between adjacent annual outputs"
                                : ""}
                          </div>
                        );
                      })}
                    </div>
                    <p className="mt-1 text-[10px] text-ink-500">{policyLayerSceneNote(layer.id)}</p>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-xs leading-relaxed text-ink-500">
              No supported city-wide effect layers are available for this policy.
            </p>
          )}
          {policyVisualLayers.length > 0 && (
            <div className="mt-3 rounded-lg border border-white/5 bg-black/10 p-2.5 text-[10px] leading-relaxed text-ink-400">
              <p>
                Physical objects follow each intervention&apos;s cumulative implementation schedule. Representative placements are illustrative where project coordinates are unavailable.
              </p>
              <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-0.5 w-3 bg-[#72d69a]" /> Beneficial direction
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-0.5 w-3 bg-[#ef766a]" /> Adverse direction
                </span>
              </div>
            <p className="mt-1">Mapped buildings and roads stay fixed. Indicators without supported physical interventions remain in the annual metrics.</p>
            </div>
          )}
          {policyEffectSet?.unsupportedInterventions.length ? (
            <div className="mt-3 rounded-lg border border-amber-300/10 bg-amber-300/[0.04] p-2.5 text-[10px] leading-relaxed text-amber-100/70">
              <p className="font-medium">No supported visual mapping</p>
              {policyEffectSet.unsupportedInterventions.map((item) => (
                <p key={item.sourceInterventionId} className="mt-1">
                  {item.displayLabel}: {item.reason}
                </p>
              ))}
            </div>
          ) : null}
          <p className="mt-3 rounded-lg border border-amber-300/10 bg-amber-300/[0.04] p-2.5 text-[10px] leading-relaxed text-amber-100/70">
            Effects use this simulation source&apos;s annual baseline and projected values, interpolating only between adjacent valid years. City-wide aggregates are not assigned to buildings, roads, wards, or facilities without spatial evidence.
          </p>
        </div>

        <div className="mt-4 border-t border-white/10 pt-3">
          <p className="text-[10px] font-medium uppercase tracking-wide text-ink-500">Policy interventions</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {impact.visualization.interventions.map((intervention) => (
              <span key={intervention.id} className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-1 text-[10px] text-ink-300">
                {intervention.name}
              </span>
            ))}
          </div>
        </div>

        <details className="mt-4 border-t border-white/10 pt-3">
          <summary className="cursor-pointer text-sm font-semibold text-ink-100">
            Compare another policy
          </summary>
          <p className="mt-2 text-[10px] leading-relaxed text-ink-500">
            Alternatives come from the same scenario and use the same Pune geography and selected year. Only shared indicators with matching simulation source and baseline are compared.
          </p>
          {policyQuery.isError && (
            <p className="mt-2 text-[10px] text-amber-200">
              Could not load this policy&apos;s scenario, so alternatives are unavailable.
            </p>
          )}
          {scenarioPoliciesQuery.isError && (
            <div className="mt-2 text-[10px] text-amber-200">
              <p>Could not load policy alternatives.</p>
              <button
                className="mt-1 underline"
                onClick={() => scenarioPoliciesQuery.refetch()}
              >Retry</button>
            </div>
          )}
          <label className="mt-3 block text-[10px] text-ink-400" htmlFor="comparison-policy">
            Compare with
          </label>
          <select
            id="comparison-policy"
            value={comparisonPolicyId}
            onChange={(event) => setComparisonPolicyId(event.target.value)}
            disabled={scenarioPoliciesQuery.isLoading || !comparisonCandidates.length}
            className="mt-1 w-full rounded-lg border border-white/10 bg-[#0b151c] px-2.5 py-2 text-xs text-ink-100 disabled:opacity-50"
          >
            <option value="">
              {scenarioPoliciesQuery.isLoading
                ? "Loading alternatives…"
                : comparisonCandidates.length
                  ? "Choose an alternative…"
                  : "No alternatives available"}
            </option>
            {comparisonCandidates.map((policy) => (
              <option key={policy.id} value={policy.id}>{policy.name}</option>
            ))}
          </select>

          {comparisonPolicyId && comparisonImpactQuery.isLoading && (
            <p className="mt-3 text-xs text-ink-400">Loading the alternative&apos;s annual simulation…</p>
          )}
          {comparisonPolicyId && comparisonImpactQuery.isError && (
            <div className="mt-3 text-[10px] text-amber-200">
              <p>Could not load the alternative&apos;s simulation.</p>
              <button
                className="mt-1 underline"
                onClick={() => comparisonImpactQuery.refetch()}
              >Retry</button>
            </div>
          )}
          {comparisonImpact && comparisonResult && (
            <div className="mt-3 space-y-3">
              <div className="rounded-lg bg-white/[0.04] p-2.5 text-[10px] text-ink-300">
                <p className="font-medium text-ink-100">
                  {impact.policy_name} vs {comparisonImpact.policy_name}
                </p>
                <p className="mt-1">
                  Shared simulation year: {formatYear(selectedYear)} · {impact.source === "legacy_simulation" ? "legacy simulation" : "Simulation v2"}
                </p>
                {comparisonYearData?.interpolatedFrom
                  && Object.keys(comparisonYearData.indicators).length > 0 && (
                  <p className="mt-1 text-sky-200/70">
                    Alternative values are interpolated between {comparisonYearData.interpolatedFrom.startYear} and {comparisonYearData.interpolatedFrom.endYear}.
                  </p>
                )}
              </div>

              {comparisonResult.reason && (
                <p className="rounded-lg border border-amber-300/10 bg-amber-300/[0.04] p-2.5 text-[10px] leading-relaxed text-amber-100/70">
                  {comparisonResult.reason}
                </p>
              )}
              {comparisonResult.rows.some((row) => row.comparable) && (
                <div className="overflow-x-auto rounded-lg border border-white/5">
                  <table className="w-full min-w-[400px] text-left text-[10px]">
                    <thead className="bg-white/[0.04] text-ink-500">
                      <tr>
                        <th className="p-2">Indicator · baseline</th>
                        <th className="p-2">{impact.policy_name}</th>
                        <th className="p-2">{comparisonImpact.policy_name}</th>
                        <th className="p-2">Difference</th>
                      </tr>
                    </thead>
                    <tbody>
                      {comparisonResult.rows.filter((row) => row.comparable).map((row) => (
                        <tr key={row.id} className="border-t border-white/5 text-ink-300">
                          <td className="p-2">
                            {row.name}
                            <span className="block text-ink-500">
                              {formatNumber(row.baselineValue ?? 0, 3)} {row.unit} baseline
                            </span>
                          </td>
                          <td className="p-2">
                            {formatNumber(row.primaryProjectedValue ?? 0, 3)} {row.unit}
                          </td>
                          <td className="p-2">
                            {formatNumber(row.comparisonProjectedValue ?? 0, 3)} {row.unit}
                          </td>
                          <td className="p-2">
                            {row.projectedDifference !== null && row.projectedDifference > 0 ? "+" : ""}
                            {row.projectedDifference === null ? "Unavailable" : formatNumber(row.projectedDifference, 4)} {row.unit}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {comparisonResult.rows.some((row) => !row.comparable) && (
                <p className="text-[10px] leading-relaxed text-amber-100/60">
                  Some indicators are omitted because their annual values or baselines are unavailable or differ.
                </p>
              )}

              {comparisonResult.compatible && (
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { name: impact.policy_name, layers: policyVisualLayers },
                    { name: comparisonImpact.policy_name, layers: comparisonLayers },
                  ].map((scenario) => (
                    <div key={scenario.name} className="rounded-lg bg-white/[0.04] p-2">
                      <p className="truncate text-[10px] font-medium text-ink-200">{scenario.name} · visual effects</p>
                      {scenario.layers.length ? scenario.layers.map((layer) => (
                        <p key={layer.id} className="mt-1 text-[10px] text-ink-400">
                          {layer.displayLabel}: {layer.normalizedIntensity === null
                            ? "no annual intensity"
                            : `${Math.round(layer.normalizedIntensity * 100)}%`}
                        </p>
                      )) : (
                        <p className="mt-1 text-[10px] text-ink-500">No supported city-wide layers</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
              <p className="text-[10px] leading-relaxed text-ink-500">
                Indicator comparison is descriptive. Physical markers show representative buildout progress and do not predict project sites.
              </p>
            </div>
          )}
        </details>
        </details>
      </aside>

      <div className="absolute bottom-0 z-10 w-full border-t border-white/10 bg-[#071015]/82 px-4 pb-2 pt-2 md:px-8">
        <div className="mx-auto max-w-5xl">
          <div className="mb-1 flex items-center justify-between gap-3 text-[10px] text-ink-400">
            <span>ANNUAL SIMULATION TIMELINE</span>
            <span>Between years, interpolate only adjacent valid annual outputs.</span>
          </div>
          <div className="relative mb-0.5 h-5">
            {milestones.map((year, index) => {
              const position = playbackTargetYear === startYear
                ? 0
                : (year - startYear) / (playbackTargetYear - startYear) * 100;
              return (
                <button
                  key={year}
                  className="absolute top-0 -translate-x-1/2 text-[10px] text-ink-400 hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-300"
                  style={{ left: `${position}%` }}
                  onClick={() => { pauseTimeline(); selectYear(year); }}
                  aria-label={`${index === 0 ? "Start" : year === milestones[milestones.length - 1] ? "Target" : "Milestone"} year ${year}`}
                >
                  <span className={`mb-1 block mx-auto h-1.5 w-1.5 rounded-full ${year === selectedYear ? "bg-emerald-300" : "bg-ink-500"}`} />
                  {index === 0 ? `START · ${year}` : year === milestones[milestones.length - 1] ? `TARGET · ${year}` : year}
                </button>
              );
            })}
          </div>
          <input
            type="range"
            min={startYear}
            max={playbackTargetYear}
            step={0.05}
            value={selectedYear}
            aria-label="Simulation year"
            aria-valuetext={`Year ${formatYear(selectedYear)}`}
            onChange={(event) => { pauseTimeline(); selectYear(Number(event.target.value)); }}
            className="h-1.5 w-full cursor-pointer accent-emerald-300"
          />
          <div className="mt-1.5 flex items-center justify-between gap-3">
            <div className="hidden text-[10px] text-ink-500 sm:block">
              {impact.source === "legacy_simulation" ? "Existing ClimateVerse simulation" : "Policy Simulation v2"} · no extrapolation
            </div>
            <div className="mx-auto flex items-center gap-2 sm:mx-0">
              <button
                className="rounded-lg border border-white/10 p-2 text-ink-300 hover:bg-white/10 disabled:opacity-40"
                aria-label="Previous year"
                disabled={selectedYear <= startYear}
                onClick={() => { pauseTimeline(); previousYear(); }}
              ><ChevronLeft className="h-4 w-4" /></button>
              <Button
                onClick={togglePlayback}
                aria-label={playing ? "Pause timeline" : "Play timeline"}
                disabled={playbackTargetYear <= startYear}
              >{playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                <span>{playing ? "Pause" : "Play"}</span>
              </Button>
              <button
                className="rounded-lg border border-white/10 p-2 text-ink-300 hover:bg-white/10 disabled:opacity-40"
                aria-label="Next year"
                disabled={selectedYear >= playbackTargetYear}
                onClick={() => { pauseTimeline(); nextYear(); }}
              ><ChevronRight className="h-4 w-4" /></button>
              <button
                className="ml-1 rounded-lg border border-white/10 p-2 text-ink-300 hover:bg-white/10"
                aria-label="Reset timeline and camera"
                onClick={() => { resetTimeline(); cameraActions?.reset(); }}
              ><RotateCcw className="h-4 w-4" /></button>
              <label className="ml-1 flex items-center gap-1.5 text-[10px] text-ink-400">
                Speed
                <select
                  aria-label="Playback speed"
                  value={playbackSpeed}
                  onChange={(event) => {
                    const speed = parsePlaybackSpeed(event.target.value);
                    if (speed !== null) setPlaybackSpeed(speed);
                  }}
                  className="rounded-md border border-white/10 bg-[#0b151c] px-1.5 py-1.5 text-xs text-ink-100"
                >
                  {PLAYBACK_SPEEDS.map((speed) => (
                    <option key={speed} value={speed}>{speed}×</option>
                  ))}
                </select>
              </label>
            </div>
            <div className="hidden text-right text-[10px] text-ink-500 sm:block">
              {formatYear(selectedYear)} · {Math.round(Math.min(1, Math.max(0, timelineProgress)) * 100)}%
            </div>
            <div className="hidden text-right text-[10px] text-ink-500 md:block">
              <span className="text-emerald-200">{basemapAvailable === null
                ? "OSM tiles loading"
                : basemapAvailable
                  ? geographyQuery.data.sources.osm.available ? "OSM vectors + raster" : "OSM raster basemap"
                  : "OSM raster tiles unavailable"}</span>
              {" · "}{geographyQuery.data.sources.terrain.available ? "SRTM terrain" : "flat terrain"}
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}
