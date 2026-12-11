import type { CityGeography } from "@/lib/geography";

export interface TerrainElevationRange {
  minimum: number;
  maximum: number;
}

const elevationRangeCache = new WeakMap<CityGeography, TerrainElevationRange>();

export function terrainElevationRange(geography: CityGeography): TerrainElevationRange {
  const cached = elevationRangeCache.get(geography);
  if (cached) return cached;

  let minimum = Number.POSITIVE_INFINITY;
  let maximum = Number.NEGATIVE_INFINITY;
  for (const row of geography.terrain.elevations_m) {
    for (const elevation of row) {
      if (typeof elevation !== "number" || !Number.isFinite(elevation)) continue;
      minimum = Math.min(minimum, elevation);
      maximum = Math.max(maximum, elevation);
    }
  }
  const range = Number.isFinite(minimum) && Number.isFinite(maximum)
    ? { minimum, maximum }
    : { minimum: 0, maximum: 0 };
  elevationRangeCache.set(geography, range);
  return range;
}

export function sampleElevation(
  geography: CityGeography,
  latitude: number,
  longitude: number,
) {
  const { grid_size: size, elevations_m: grid, available } = geography.terrain;
  if (!available || size < 2 || grid.length !== size) return 0;

  const row = Math.max(0, Math.min(
    size - 1,
    (latitude - geography.bounds.south) / (geography.bounds.north - geography.bounds.south) * (size - 1),
  ));
  const column = Math.max(0, Math.min(
    size - 1,
    (longitude - geography.bounds.west) / (geography.bounds.east - geography.bounds.west) * (size - 1),
  ));
  const lowerRow = Math.floor(row);
  const upperRow = Math.min(size - 1, lowerRow + 1);
  const leftColumn = Math.floor(column);
  const rightColumn = Math.min(size - 1, leftColumn + 1);
  const rowFraction = row - lowerRow;
  const columnFraction = column - leftColumn;
  const corners: Array<{ value: number | null | undefined; weight: number }> = [
    { value: grid[lowerRow]?.[leftColumn], weight: (1 - rowFraction) * (1 - columnFraction) },
    { value: grid[lowerRow]?.[rightColumn], weight: (1 - rowFraction) * columnFraction },
    { value: grid[upperRow]?.[leftColumn], weight: rowFraction * (1 - columnFraction) },
    { value: grid[upperRow]?.[rightColumn], weight: rowFraction * columnFraction },
  ];

  let weightedElevation = 0;
  let totalWeight = 0;
  for (const { value, weight } of corners) {
    if (typeof value !== "number" || !Number.isFinite(value) || weight <= 0) continue;
    weightedElevation += value * weight;
    totalWeight += weight;
  }
  return totalWeight > 0
    ? weightedElevation / totalWeight
    : terrainElevationRange(geography).minimum;
}
