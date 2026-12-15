"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type PlaybackSpeed = 0.5 | 1 | 2 | 4;

export const PLAYBACK_SPEEDS: PlaybackSpeed[] = [0.5, 1, 2, 4];

export function getPolicyTimelineTarget(
  startYear: number,
  endYear: number,
  deadline: number | null,
) {
  return Math.max(startYear, Math.min(endYear, deadline ?? endYear));
}

function clampYear(year: number, startYear: number, targetYear: number) {
  return Math.max(startYear, Math.min(targetYear, year));
}

export function usePolicyTimeline(
  startYear: number,
  targetYear: number,
  policyKey: string,
  initialYear = startYear,
) {
  const initial = clampYear(initialYear, startYear, targetYear);
  const [year, setYear] = useState(initial);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<PlaybackSpeed>(1);
  const yearRef = useRef(initial);

  const selectYear = useCallback((requestedYear: number) => {
    const nextYear = clampYear(requestedYear, startYear, targetYear);
    yearRef.current = nextYear;
    setYear(nextYear);
  }, [startYear, targetYear]);

  const pause = useCallback(() => setPlaying(false), []);

  const reset = useCallback(() => {
    pause();
    selectYear(startYear);
  }, [pause, selectYear, startYear]);

  const togglePlayback = useCallback(() => {
    if (playing) {
      pause();
      return;
    }
    if (targetYear <= startYear) return;
    if (yearRef.current >= targetYear) selectYear(startYear);
    setPlaying(true);
  }, [pause, playing, selectYear, startYear, targetYear]);

  const previousYear = useCallback(() => {
    const currentYear = yearRef.current;
    const nearestAnnualYear = Math.round(currentYear);
    const nextYear = Math.abs(currentYear - nearestAnnualYear) < 0.001
      ? nearestAnnualYear - 1
      : Math.floor(currentYear);
    selectYear(nextYear);
  }, [selectYear]);

  const nextYear = useCallback(() => {
    const currentYear = yearRef.current;
    const nearestAnnualYear = Math.round(currentYear);
    const nextYear = Math.abs(currentYear - nearestAnnualYear) < 0.001
      ? nearestAnnualYear + 1
      : Math.ceil(currentYear);
    selectYear(nextYear);
  }, [selectYear]);

  useEffect(() => {
    const initial = clampYear(initialYear, startYear, targetYear);
    yearRef.current = initial;
    setYear(initial);
    setPlaying(false);
  }, [initialYear, policyKey, startYear, targetYear]);

  useEffect(() => {
    if (!playing || targetYear <= startYear) return;

    let previousTick = performance.now();
    const timer = window.setInterval(() => {
      const currentTick = performance.now();
      const elapsedSeconds = Math.min(0.25, (currentTick - previousTick) / 1000);
      previousTick = currentTick;
      const next = yearRef.current + elapsedSeconds * speed;

      if (next >= targetYear) {
        selectYear(targetYear);
        setPlaying(false);
      } else {
        selectYear(next);
      }
    // Keep annual outputs, metrics, and scene buildout moving smoothly together.
    }, 50);

    return () => window.clearInterval(timer);
  }, [playing, policyKey, selectYear, speed, startYear, targetYear]);

  return {
    year,
    playing,
    speed,
    setSpeed,
    selectYear,
    pause,
    reset,
    togglePlayback,
    previousYear,
    nextYear,
    progress: targetYear === startYear
      ? 1
      : (year - startYear) / (targetYear - startYear),
  };
}
