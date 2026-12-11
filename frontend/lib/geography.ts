export interface GeographicFeature {
  id: string;
  kind: "building" | "road" | "water" | "green" | "tree" | "boundary";
  name: string | null;
  tags: Record<string, string>;
  paths: [number, number][][];
  height_m: number | null;
  height_source: "osm_height" | "estimated_from_osm_levels" | "footprint_only" | "not_applicable";
}

export interface CityGeography {
  city: { id: string; name: string };
  center: { latitude: number; longitude: number };
  bounds: {
    south: number;
    west: number;
    north: number;
    east: number;
    zoom: number;
    tile_x_min: number;
    tile_x_max: number;
    tile_y_min: number;
    tile_y_max: number;
  };
  features: GeographicFeature[];
  counts: Record<GeographicFeature["kind"], number>;
  building_height_sources: Record<"osm_height" | "estimated_from_osm_levels" | "footprint_only", number>;
  terrain: {
    source: string;
    grid_size: number;
    elevations_m: (number | null)[][];
    available: boolean;
  };
  sources: {
    osm: {
      name: string;
      license: string;
      attribution: string;
      method: string;
      available: boolean;
      cached: boolean;
      partial: boolean;
      error: string | null;
    };
    terrain: { name: string; available: boolean; cached: boolean; error: string | null };
  };
  limitations: string[];
}
