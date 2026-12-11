"use client";

import { useEffect, useRef } from "react";
import * as L from "leaflet";
import type { CityGeography, GeographicFeature } from "@/lib/geography";

function isClosedRing(path: [number, number][]) {
  return path.length >= 4
    && path[0][0] === path[path.length - 1][0]
    && path[0][1] === path[path.length - 1][1];
}

function featureStyle(feature: GeographicFeature): L.PathOptions {
  if (feature.kind === "tree") {
    return { color: "#e5f4cd", weight: 1, fillColor: "#398a57", fillOpacity: 0.9 };
  }
  if (feature.kind === "boundary") {
    return { color: "#e05555", weight: 3, dashArray: "8 6", fill: false };
  }
  if (feature.kind === "water") {
    return { color: "#279ec4", weight: 3, fillColor: "#279ec4", fillOpacity: 0.3 };
  }
  if (feature.kind === "green") {
    return { color: "#4b8b55", weight: 1, fillColor: "#4b8b55", fillOpacity: 0.32 };
  }
  if (feature.kind === "building") {
    return {
      color: "#775e44",
      weight: 0.7,
      fillColor: feature.tags.building === "industrial" ? "#898e91" : "#c5a77f",
      fillOpacity: 0.74,
    };
  }
  const highway = feature.tags.highway;
  return {
    color: highway === "motorway" || highway === "trunk" ? "#d69035" : "#f7f5ee",
    weight: highway === "motorway" || highway === "trunk" ? 4 : highway === "primary" ? 3 : 1.5,
    opacity: 0.95,
  };
}

function addFeature(map: L.Map, feature: GeographicFeature) {
  const style = featureStyle(feature);
  if (feature.kind === "tree") {
    const point = feature.paths[0]?.[0];
    if (point) {
      const marker = L.circleMarker(point, { ...style, radius: 3 });
      if (feature.name) marker.bindTooltip(feature.name);
      marker.addTo(map);
    }
    return;
  }
  for (const path of feature.paths) {
    const latLngs: L.LatLngExpression[] = path;
    const polygon = isClosedRing(path)
      && (feature.kind === "building" || feature.kind === "green" || feature.kind === "water");
    const layer = polygon
      ? L.polygon(latLngs, style)
      : L.polyline(latLngs, style);
    if (feature.name) layer.bindTooltip(feature.name);
    layer.addTo(map);
  }
}

export default function PuneGeographyMap({
  geography,
  onTileStatus,
}: {
  geography: CityGeography;
  onTileStatus: (status: "loading" | "ready" | "error") => void;
}) {
  const mapElement = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!mapElement.current) return;

    onTileStatus("loading");
    const bounds: L.LatLngBoundsExpression = [
      [geography.bounds.south, geography.bounds.west],
      [geography.bounds.north, geography.bounds.east],
    ];
    const map = L.map(mapElement.current, { scrollWheelZoom: true, preferCanvas: true })
      .fitBounds(bounds, { padding: [12, 12] });
    const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
    });
    tiles.on("loading", () => onTileStatus("loading"));
    tiles.on("tileload", () => onTileStatus("ready"));
    tiles.on("tileerror", () => onTileStatus("error"));
    tiles.addTo(map);

    geography.features.forEach((feature) => addFeature(map, feature));
    return () => { map.remove(); };
  }, [geography, onTileStatus]);

  return <div ref={mapElement} className="h-full w-full" />;
}
