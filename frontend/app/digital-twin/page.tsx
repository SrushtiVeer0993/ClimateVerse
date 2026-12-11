"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Download, FastForward, LoaderCircle, Orbit, Pause, Play, Rewind, SkipBack, Video } from "lucide-react";
import AppShell from "@/components/AppShell";
import { Button, Card } from "@/components/ui";
import { ErrorState, Skeleton } from "@/components/Kpi";
import { api } from "@/lib/api";
import type { Policy } from "@/lib/api";
import { useAppStore } from "@/lib/store";
import type { PolicyImpactResult, PolicyImpactValue } from "@/lib/policyImpact";
import type { CityGeography } from "@/lib/geography";
import { derivePolicyVisualEffects, policyImpactAtYear } from "@/lib/futureCity";

const DigitalTwinScene = dynamic(() => import("@/components/DigitalTwinScene"), { ssr: false });
const PuneGeographyMap = dynamic(() => import("@/components/PuneGeographyMap"), { ssr: false });

function signed(value: number, precision = 2) {
  const rounded = Number(value.toFixed(precision));
  return `${rounded > 0 ? "+" : ""}${rounded.toLocaleString(undefined, { maximumFractionDigits: precision })}`;
}

function impactIsImprovement(metric: PolicyImpactValue) {
  return metric.direction === "higher_is_better" ? metric.delta > 0 : metric.delta < 0;
}

export default function DigitalTwinPage() {
  const router = useRouter();
  const { cityId, currentYear, setYear, policyId, setPolicy } = useAppStore();
  const [playing, setPlaying] = useState(false);
  const [timelinePolicyId, setTimelinePolicyId] = useState<string | null>(null);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const cityCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const cancelRef = useRef(false);
  const [recording, setRecording] = useState(false);
  const [recordProgress, setRecordProgress] = useState(0);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);
  const [recordError, setRecordError] = useState<string | null>(null);
  const [basemapAvailable, setBasemapAvailable] = useState<boolean | null>(null);
  const [tileStatus, setTileStatus] = useState<"loading" | "ready" | "error">("loading");
  const [mapMode, setMapMode] = useState<"map" | "3d">("map");

  useEffect(() => {
    setBasemapAvailable(null);
    setTileStatus("loading");
    setMapMode("map");
  }, [cityId]);

  const geographyQuery = useQuery({
    queryKey: ["digital-twin-geography", cityId],
    queryFn: async () => (await api.get<CityGeography>(`/api/digital-twin/${cityId}/geography`)).data,
    enabled: !!cityId,
    staleTime: 30 * 1000,
    retry: 1,
  });

  const policiesQuery = useQuery({
    queryKey: ["digital-twin-policies", cityId],
    queryFn: async () => (await api.get<Policy[]>(`/api/policies/city/${cityId}`)).data,
    enabled: !!cityId,
    staleTime: 5 * 60 * 1000,
  });

  const policyQuery = useQuery({
    queryKey: ["digital-twin-policy-impact", cityId, policyId],
    queryFn: async () => (await api.get<PolicyImpactResult>(
      `/api/digital-twin/${cityId}/policy-impact`, { params: { policy_id: policyId }, },
    )).data,
    enabled: !!cityId && !!policyId,
    staleTime: 60 * 1000,
  });

  const activePolicyQuery = useQuery({
    queryKey: ["policy-detail", policyId],
    queryFn: async () => (await api.get(`/api/policies/${policyId}`)).data,
    enabled: !!policyId,
  });

  useEffect(() => {
    const availablePolicies = policiesQuery.data ?? [];
    if (availablePolicies.length && !availablePolicies.some((policy) => policy.id === policyId)) {
      setPolicy(availablePolicies[0].id);
    }
  }, [policiesQuery.data, policyId, setPolicy]);

  const impact = policyQuery.data;
  const startYear = impact?.start_year ?? 2026;
  const endYear = impact?.end_year ?? 2050;
  const years = useMemo(() => {
    const result = [];
    for (let year = startYear; year <= endYear; year++) result.push(year);
    return result;
  }, [startYear, endYear]);
  const selectedYear = Math.min(endYear, Math.max(startYear, currentYear));
  const yearData = impact ? policyImpactAtYear(impact, selectedYear) : null;
  const indicators = yearData?.indicators ?? {};
  const metricRows = Object.values(indicators);
  const impactLines = metricRows.slice(0, 3).map((metric) =>
    `${metric.name}: ${metric.baseline.toLocaleString()} → ${metric.projected.toLocaleString()} ${metric.unit}`,
  );
  const policyEffectSet = useMemo(
    () => impact ? derivePolicyVisualEffects(impact, selectedYear) : null,
    [impact, selectedYear],
  );
  useEffect(() => {
    setPlaying(false);
    setTimelinePolicyId(null);
  }, [policyId]);

  useEffect(() => {
    if (!impact || impact.policy_id !== policyId || timelinePolicyId === policyId) return;
    setPlaying(false);
    setYear(impact.start_year);
    setTimelinePolicyId(policyId);
  }, [impact, policyId, setYear, timelinePolicyId]);

  useEffect(() => {
    if (impact?.policy_id === policyId && timelinePolicyId === policyId && currentYear !== selectedYear) {
      setYear(selectedYear);
    }
  }, [currentYear, impact?.policy_id, policyId, selectedYear, setYear, timelinePolicyId]);

  useEffect(() => {
    if (playing) {
      intervalRef.current = setInterval(() => {
        setYear(currentYear >= endYear ? startYear : currentYear + 1);
      }, 900);
    } else if (intervalRef.current) {
      clearInterval(intervalRef.current);
    }
    return () => { if (intervalRef.current) clearInterval(intervalRef.current); };
  }, [playing, currentYear, startYear, endYear, setYear]);

  const waitFrames = (count: number) => new Promise<void>((resolve) => {
    let left = count;
    const step = () => { left -= 1; if (left <= 0) resolve(); else requestAnimationFrame(step); };
    requestAnimationFrame(step);
  });

  const startRecording = useCallback(async () => {
    if (!impact?.available) return;
    const canvas = cityCanvasRef.current;
    if (!canvas || typeof canvas.captureStream !== "function" || typeof MediaRecorder === "undefined") {
      setRecordError("This browser does not support recording the 3D view.");
      return;
    }
    setRecordError(null);
    setVideoUrl(null);
    setPlaying(false);
    cancelRef.current = false;
    setRecording(true);
    setRecordProgress(0);

    const stream = canvas.captureStream(24);
    const mimeType = ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"]
      .find((type) => MediaRecorder.isTypeSupported?.(type)) || "video/webm";
    const recorder = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: 4_000_000 });
    chunksRef.current = [];
    recorder.ondataavailable = (event) => { if (event.data.size) chunksRef.current.push(event.data); };
    const stopped = new Promise<void>((resolve) => {
      recorder.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: mimeType });
        setVideoUrl(URL.createObjectURL(blob));
        resolve();
      };
    });
    recorderRef.current = recorder;
    recorder.start();
    setYear(startYear);
    await waitFrames(6);
    for (let index = 0; index < years.length; index++) {
      if (cancelRef.current) break;
      setYear(years[index]);
      setRecordProgress(Math.round(((index + 1) / years.length) * 100));
      await waitFrames(3);
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    await waitFrames(8);
    if (recorder.state !== "inactive") recorder.stop();
    stream.getTracks().forEach((track) => track.stop());
    await stopped;
    setRecording(false);
  }, [impact?.available, years, setYear, startYear]);

  function cancelRecording() {
    cancelRef.current = true;
    if (recorderRef.current && recorderRef.current.state !== "inactive") recorderRef.current.stop();
    setRecording(false);
  }

  const yearButtons = years.filter((year) => year === startYear || year === endYear || year % 5 === 0);

  return (
    <AppShell title="Policy impact simulation" subtitle={activePolicyQuery.data?.name
      ? `3D city context and simulated outcomes for ${activePolicyQuery.data.name}`
      : "Explore city systems and policy outcomes over time"}>
      <Card className="mb-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={() => { setPlaying(false); setYear(startYear); }} disabled={!impact?.available}><SkipBack className="h-4 w-4" /></Button>
            <Button variant="ghost" onClick={() => { setPlaying(false); setYear(Math.max(startYear, selectedYear - 1)); }} disabled={!impact?.available}><Rewind className="h-4 w-4" /></Button>
            <Button onClick={() => setPlaying((value) => !value)} disabled={!impact?.available || recording}>
              {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}{playing ? "Pause" : "Play"}
            </Button>
            <Button variant="ghost" onClick={() => { setPlaying(false); setYear(Math.min(endYear, selectedYear + 1)); }} disabled={!impact?.available}><FastForward className="h-4 w-4" /></Button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {yearButtons.map((year) => <button key={year} onClick={() => { setPlaying(false); setYear(year); }} disabled={recording || !impact?.available}
              className={`rounded-full border px-3 py-1.5 text-xs transition-colors ${selectedYear === year ? "border-emerald-500/50 bg-emerald-500/20 text-emerald-300" : "border-emerald-500/10 text-ink-400 hover:bg-base-800"}`}>
              {year}
            </button>)}
          </div>
        </div>
        <input type="range" min={startYear} max={endYear} step={0.05} value={selectedYear}
          onChange={(event) => { setPlaying(false); setYear(Number(event.target.value)); }} disabled={recording || !impact?.available}
          className="mt-4 w-full accent-emerald-500" />
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-emerald-500/10 pt-4">
          {!recording ? <Button variant="outline" onClick={startRecording} disabled={!impact?.available || mapMode !== "3d"}>
            <Video className="h-4 w-4" /> Record policy impact timeline
          </Button> : <Button variant="outline" onClick={cancelRecording}>
            <LoaderCircle className="h-4 w-4 animate-spin" /> Recording {recordProgress}% (click to cancel)
          </Button>}
          {videoUrl && <a href={videoUrl} download="climateverse-policy-impact.webm"
            className="inline-flex items-center gap-2 rounded-full border border-emerald-500/40 px-5 py-2.5 text-sm text-emerald-300 hover:bg-emerald-500/10">
            <Download className="h-4 w-4" /> Download video
          </a>}
          {recordError && <p className="text-xs text-signal-coral">{recordError}</p>}
          {!recordError && !videoUrl && !recording && <p className="text-xs text-ink-500">{mapMode === "3d" ? "The recording follows the selected policy simulation year by year." : "Switch to 3D terrain to record the simulation canvas."}</p>}
        </div>
      </Card>

      <Card className="mb-5">
        <div className="flex flex-wrap items-center gap-3">
          <label htmlFor="digital-twin-policy" className="text-sm font-medium text-ink-200">Policy</label>
          <select
            id="digital-twin-policy"
            value={policyId ?? ""}
            onChange={(event) => setPolicy(event.target.value)}
            disabled={policiesQuery.isLoading || !policiesQuery.data?.length}
            className="min-w-64 rounded-lg border border-emerald-500/20 bg-base-900 px-3 py-2 text-sm text-ink-100"
          >
            {!policiesQuery.data?.length && <option value="">{policiesQuery.isLoading ? "Loading policies…" : "No policies available"}</option>}
            {policiesQuery.data?.map((policy) => <option key={policy.id} value={policy.id}>{policy.name}</option>)}
          </select>
          <Button
            onClick={() => policyId && router.push(`/digital-twin/future/${encodeURIComponent(policyId)}`)}
            disabled={!policyId || policiesQuery.isLoading}
          >
            <Orbit className="h-4 w-4" /> Explore 3D Future
          </Button>
          {policiesQuery.isError && <button className="text-xs text-signal-coral" onClick={() => policiesQuery.refetch()}>Could not load policies. Retry</button>}
        </div>
      </Card>

      {geographyQuery.isLoading && <Skeleton className="h-[60vh] w-full" />}
      {geographyQuery.isError && <ErrorState message="Could not load the geographic city model." onRetry={() => geographyQuery.refetch()} />}
      {policyId && policyQuery.isLoading && <Skeleton className="mb-5 h-24 w-full" />}
      {policyId && policyQuery.isError && <ErrorState message="Could not load the policy simulation." onRetry={() => policyQuery.refetch()} />}

      {geographyQuery.data && (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
          <Card className="relative h-[65vh] !p-0 overflow-hidden">
            {mapMode === "map" ? (
              <PuneGeographyMap
                geography={geographyQuery.data}
                onTileStatus={setTileStatus}
              />
            ) : (
              <DigitalTwinScene
                data={geographyQuery.data}
                year={selectedYear}
                impactLines={impactLines}
                policyEffectSet={policyEffectSet}
                onBasemapStatus={setBasemapAvailable}
                canvasRef={(canvas) => { cityCanvasRef.current = canvas; }}
              />
            )}
            <div className="absolute left-3 top-3 z-[1000] max-w-[min(34rem,calc(100%-1.5rem))] rounded-lg border border-white/10 bg-base-900/90 px-3 py-2 text-[11px] text-ink-200">
              <div className="flex items-center justify-between gap-3">
                <p className="font-medium">Pune · open geographic data</p>
                <div className="flex shrink-0 gap-1">
                  <button onClick={() => setMapMode("map")} className={`rounded px-2 py-1 ${mapMode === "map" ? "bg-emerald-500/25 text-emerald-200" : "text-ink-400"}`}>Map</button>
                  <button onClick={() => setMapMode("3d")} className={`rounded px-2 py-1 ${mapMode === "3d" ? "bg-emerald-500/25 text-emerald-200" : "text-ink-400"}`}>3D terrain</button>
                </div>
              </div>
              <p className="mt-1 text-ink-400">
                {geographyQuery.data.counts.building.toLocaleString()} OSM buildings · {geographyQuery.data.counts.road.toLocaleString()} road ways · {geographyQuery.data.counts.green.toLocaleString()} green areas · {geographyQuery.data.counts.water.toLocaleString()} water features · {geographyQuery.data.counts.tree.toLocaleString()} mapped trees
              </p>
              <p className="mt-1 text-ink-400">
                Kasba Peth–Shaniwar Wada · {geographyQuery.data.bounds.south.toFixed(3)}–{geographyQuery.data.bounds.north.toFixed(3)}°N, {geographyQuery.data.bounds.west.toFixed(3)}–{geographyQuery.data.bounds.east.toFixed(3)}°E
              </p>
              <p className="mt-1 text-ink-400">
                {mapMode === "map"
                  ? tileStatus === "loading" ? "OpenStreetMap map tiles loading" : tileStatus === "ready" ? "OpenStreetMap map tiles visible" : "OpenStreetMap map tiles unavailable"
                  : basemapAvailable === null ? "3D terrain initializing" : basemapAvailable ? "3D OSM raster texture loaded" : "3D OSM raster texture unavailable"}
                {" · "}{geographyQuery.data.sources.osm.available
                  ? geographyQuery.data.sources.osm.cached ? "cached OSM vector data" : `OSM vectors · ${geographyQuery.data.sources.osm.method}`
                  : "OSM vector geometry unavailable"}
                {" · "}{geographyQuery.data.sources.terrain.available
                  ? geographyQuery.data.sources.terrain.error ? "partial SRTM terrain sample" : "SRTM terrain surface"
                  : "flat fallback; elevation unavailable"}
              </p>
              <p className="mt-1 text-ink-500">
                Heights: {geographyQuery.data.building_height_sources.osm_height} tagged · {geographyQuery.data.building_height_sources.estimated_from_osm_levels} estimated from levels · {geographyQuery.data.building_height_sources.footprint_only} illustrative
              </p>
              {!geographyQuery.data.sources.osm.available && <p className="mt-1 text-amber-200">OSM vector download failed; the basemap still shows mapped streets and places.</p>}
            </div>
            <div className="absolute bottom-3 left-3 z-[1000] max-w-[min(35rem,calc(100%-1.5rem))] rounded-lg border border-white/10 bg-base-900/90 px-3 py-2 text-[10px] leading-relaxed text-ink-300">
              <p>
                <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer" className="underline">{geographyQuery.data.sources.osm.attribution}</a>
                {" · "}
                <a href="https://www.opentopodata.org/" target="_blank" rel="noreferrer" className="underline">{geographyQuery.data.terrain.source}</a>
              </p>
              <p className="text-ink-500">Individual OSM footprints, road surfaces, mapped green/water areas and tree points; procedural trees are illustrative. Untagged building heights are illustrative. Terrain is sampled and generalized.</p>
            </div>
            <div className="pointer-events-none absolute right-3 top-3 max-h-[45%] max-w-64 overflow-auto rounded-lg border border-white/10 bg-base-900/90 p-3">
              <p className="mb-2 text-[11px] font-semibold text-ink-100">Policy outcomes · city-wide modeled</p>
              {!impact?.visualization.interventions.length ? <p className="text-[10px] text-ink-400">Choose a policy to show its registry-mapped interventions. No facility locations are inferred.</p>
                : <div className="space-y-1.5">
                  {impact.visualization.interventions.map((intervention) => (
                    <div key={intervention.id} className="flex items-center gap-2 text-[10px] text-ink-300">
                      <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: intervention.visual.color }} />
                      <span className="truncate">{intervention.name}</span>
                      <span className="ml-auto shrink-0 text-ink-500">{intervention.quantity?.toLocaleString() ?? "—"} {intervention.unit}</span>
                    </div>
                  ))}
                </div>}
              <p className="mt-2 border-t border-white/10 pt-2 text-[10px] leading-relaxed text-amber-200/80">
                {impact?.note ?? "Simulation outputs are not geocoded; map overlays never represent intervention sites."}
              </p>
            </div>
          </Card>
          <div className="space-y-4">
            <Card>
              <p className="mb-1 text-sm font-medium text-ink-100">{impact?.policy_name ?? "Selected policy"}</p>
              <p className="mb-3 text-xs text-ink-500">City-wide modeled outcomes · {selectedYear}</p>
              {policyQuery.isLoading && <div className="flex items-center gap-2 py-8 text-xs text-ink-400"><LoaderCircle className="h-4 w-4 animate-spin" /> Running policy simulation…</div>}
              {!policyQuery.isLoading && impact?.visualization.layers.length === 0 && <p className="py-4 text-xs text-ink-400">No registered indicator mapping for this policy. No geographic effect is inferred.</p>}
              {impact?.visualization.layers.map((layer) => {
                const availableValues = layer.indicator_ids.map((id) => indicators[id])
                  .filter((value): value is PolicyImpactValue => !!value);
                const values = availableValues.filter((value) => value.changed);
                const missingValues = layer.indicator_ids.length - availableValues.length;
                return (
                  <div key={layer.id} className="mb-2 rounded-lg bg-base-900/55 p-3 last:mb-0">
                    <div className="flex items-center gap-2 text-xs">
                      <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: layer.color }} />
                      <span className="font-medium text-ink-200">{layer.label}</span>
                      <span className="ml-auto text-[10px] uppercase tracking-wide text-ink-500">City-wide · {selectedYear}</span>
                    </div>
                    {values.length > 0 && <p className="mt-1 pl-[1.125rem] text-[10px] text-ink-400">
                      {values.map((value) => `${value.name}: ${signed(value.delta)} ${value.unit}`).join(" · ")}
                    </p>}
                    {values.length === 0 && availableValues.length > 0 && <p className="mt-1 pl-[1.125rem] text-[10px] text-ink-500">
                      No modeled change from baseline this year.
                    </p>}
                    {missingValues > 0 && <p className="mt-1 pl-[1.125rem] text-[10px] text-amber-300/80">
                      {availableValues.length ? "Some annual values are unavailable; no effects are inferred for them." : `Annual values unavailable for ${selectedYear}; no effect is inferred.`}
                    </p>}
                  </div>
                );
              })}
              {impact && <p className="mt-2 text-[11px] leading-relaxed text-ink-500">{impact.note}</p>}
            </Card>

            <Card>
              <p className="mb-3 text-sm font-medium text-ink-100">Interventions in this policy</p>
              {!impact?.visualization.interventions.length ? <p className="text-xs text-ink-500">No intervention data is available.</p> :
                <div className="space-y-2">
                  {impact.visualization.interventions.map((intervention) => <div key={intervention.id} className="rounded-lg bg-base-900/55 p-2.5">
                    <div className="flex items-center gap-2 text-xs text-ink-200">
                      <span className="h-2 w-2 rounded-full" style={{ backgroundColor: intervention.visual.color }} />
                      <span className="font-medium">{intervention.name}</span>
                      {intervention.quantity != null && <span className="ml-auto text-ink-500">{intervention.quantity.toLocaleString()} {intervention.unit}</span>}
                    </div>
                    {!intervention.supported && <p className="mt-1 text-[11px] text-amber-300">No simulation or 3D profile is registered. No effect is inferred.</p>}
                  </div>)}
                </div>}
            </Card>

            <Card>
              <div className="mb-3 flex items-center justify-between">
                <p className="text-sm font-medium text-ink-100">Baseline vs projected</p>
                <span className="text-[11px] text-ink-500">{selectedYear}</span>
              </div>
              {!impact?.available ? <p className="text-xs text-ink-500">Choose a saved policy with interventions to see its simulation metrics.</p>
                : metricRows.length ? <div className="max-h-64 space-y-3 overflow-auto pr-1">
                  {metricRows.map((metric) => <div key={metric.id} className="border-b border-white/5 pb-2 last:border-0">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="text-ink-300">{metric.name}</span>
                      <span className={metric.changed ? (impactIsImprovement(metric) ? "text-emerald-300" : "text-amber-300") : "text-ink-500"}>
                        {metric.changed ? `${signed(metric.delta)} ${metric.unit}` : "No change"}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-ink-500">
                      {metric.baseline.toLocaleString()} {metric.unit} baseline <span className="mx-1">→</span>
                      <span className="text-ink-300">{metric.projected.toLocaleString()} {metric.unit} projected</span>
                    </p>
                  </div>)}
                </div> : <p className="text-xs text-ink-500">This simulation did not produce a measurable value for the selected intervention.</p>}
            </Card>

            <Card>
              <p className="mb-2 text-sm font-medium text-ink-100">Explore the model</p>
              <ul className="space-y-1.5 text-xs text-ink-400">
                <li>Drag to rotate the mapped city; scroll to zoom.</li>
                <li>Use the year controls to compare baseline and projected values.</li>
                <li>Policy indicators are modeled at city level; no facility locations are inferred.</li>
                <li>{impact?.source === "legacy_simulation" ? "Legacy policy simulation" : "Policy Simulation v2"} supplies the projected values.</li>
              </ul>
              {geographyQuery.data.limitations.map((limitation) => <p key={limitation} className="mt-2 text-[11px] leading-relaxed text-ink-500">{limitation}</p>)}
              {!geographyQuery.data.sources.osm.available && <p className="mt-2 text-[11px] leading-relaxed text-amber-300">OpenStreetMap feature download failed: {geographyQuery.data.sources.osm.error}</p>}
              {!geographyQuery.data.sources.terrain.available && <p className="mt-2 text-[11px] leading-relaxed text-amber-300">SRTM terrain download failed: {geographyQuery.data.sources.terrain.error}</p>}
              {impact?.limitations.map((limitation) => <p key={limitation} className="mt-2 text-[11px] leading-relaxed text-ink-500">{limitation}</p>)}
            </Card>
          </div>
        </div>
      )}
    </AppShell>
  );
}
