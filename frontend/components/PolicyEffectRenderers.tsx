"use client";

import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import type { PolicyVisualLayer } from "@/lib/policyVisualLayers";
import type { PolicyVisualEffectType } from "@/lib/policyImpact";

export interface PolicyRendererUpdate {
  layerId: PolicyVisualEffectType;
  selectedYear: number;
  normalizedIntensity: number | null;
  appliedIntensity: number;
  objectUpdated: boolean;
  transitionSettled: boolean;
}

interface PolicyMaterialResponseProps {
  layer: PolicyVisualLayer | null;
  materialRef: MutableRefObject<THREE.MeshStandardMaterial | null>;
  baseColor: string;
  colorMix: number;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}

function responseColor(layer: PolicyVisualLayer) {
  switch (layer.effectDirection) {
    case "beneficial": return "#72d69a";
    case "adverse": return "#ef766a";
    case "mixed": return "#e9b65e";
    case "neutral": return "#b7c2c7";
    default: return layer.color;
  }
}

export function PolicyMaterialResponse({
  layer,
  materialRef,
  baseColor,
  colorMix,
  onRendererUpdate,
}: PolicyMaterialResponseProps) {
  const invalidate = useThree((state) => state.invalidate);
  const intensity = useRef(0);
  const reportPending = useRef(true);
  const settledReportPending = useRef(true);
  const base = useMemo(() => new THREE.Color(baseColor), [baseColor]);
  const highlight = useMemo(
    () => new THREE.Color(layer ? responseColor(layer) : baseColor),
    [baseColor, layer?.color, layer?.effectDirection],
  );
  const targetIntensity = layer?.normalizedIntensity ?? 0;

  useEffect(() => {
    reportPending.current = true;
    settledReportPending.current = true;
    invalidate();
  }, [invalidate, layer?.id, layer?.normalizedIntensity, layer?.selectedYear, layer?.effectDirection, base, highlight]);

  useFrame((_, delta) => {
    const material = materialRef.current;
    if (!layer || !material) return;

    const nextIntensity = THREE.MathUtils.damp(intensity.current, targetIntensity, 4, delta);
    const intensityChanged = Math.abs(nextIntensity - intensity.current) > 0.001;
    const nextColorMix = nextIntensity * colorMix;
    const transitionSettled = !intensityChanged
      && Math.abs(nextColorMix - targetIntensity * colorMix) <= 0.001;
    intensity.current = nextIntensity;
    material.color.copy(base).lerp(highlight, nextColorMix);

    const reportUpdate = (settled: boolean) => {
      onRendererUpdate?.({
        layerId: layer.id,
        selectedYear: layer.selectedYear,
        normalizedIntensity: layer.normalizedIntensity,
        appliedIntensity: nextIntensity,
        objectUpdated: true,
        transitionSettled: settled,
      });
    };
    if (reportPending.current) {
      reportUpdate(transitionSettled);
      reportPending.current = false;
      if (transitionSettled) settledReportPending.current = false;
    }
    if (settledReportPending.current && transitionSettled) {
      reportUpdate(true);
      settledReportPending.current = false;
    }

    if (intensityChanged) invalidate();
  });

  return null;
}
