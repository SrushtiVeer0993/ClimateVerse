"use client";

import { memo, useCallback, useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import { Bloom, EffectComposer, SSAO, Vignette } from "@react-three/postprocessing";
import { gsap } from "gsap";
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import type { CityGeography, GeographicFeature } from "@/lib/geography";
import type { PolicyVisualEffectSet } from "@/lib/futureCity";
import type { PolicyVisualLayer } from "@/lib/policyVisualLayers";
import { sampleElevation, terrainElevationRange } from "@/lib/terrain";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { PolicyMaterialResponse, type PolicyRendererUpdate } from "@/components/PolicyEffectRenderers";
import {
  BusAssetInstances,
  ChargingStationInstances,
  SolarArrayInstances,
  TreeAssetInstances,
  type InterventionAssetTransform,
} from "@/components/InterventionAssetLoader";

const HORIZONTAL_UNITS_PER_METER = 0.01;
const VERTICAL_UNITS_PER_METER = 0.1;
const INITIAL_CAMERA_DISTANCE_SCALE = 0.78;

function mercatorY(latitude: number) {
  const clamped = Math.max(-85.05112878, Math.min(85.05112878, latitude));
  const radians = THREE.MathUtils.degToRad(clamped);
  return Math.log(Math.tan(Math.PI / 4 + radians / 2));
}

function project(geography: CityGeography, latitude: number, longitude: number): [number, number] {
  const centerLatitude = (geography.bounds.north + geography.bounds.south) / 2;
  const centerLongitude = (geography.bounds.east + geography.bounds.west) / 2;
  const x = (longitude - centerLongitude) * 111320 * Math.cos(THREE.MathUtils.degToRad(centerLatitude));
  const z = (centerLatitude - latitude) * 110540;
  return [x * HORIZONTAL_UNITS_PER_METER, z * HORIZONTAL_UNITS_PER_METER];
}

function terrainHeight(geography: CityGeography, latitude: number, longitude: number) {
  return (sampleElevation(geography, latitude, longitude) - terrainElevationRange(geography).minimum)
    * VERTICAL_UNITS_PER_METER;
}

function makeTerrainGeometry(geography: CityGeography) {
  const { grid_size: size, elevations_m: grid } = geography.terrain;
  const geometry = new THREE.BufferGeometry();
  const positions: number[] = [];
  const uvs: number[] = [];
  const indices: number[] = [];
  const low = terrainElevationRange(geography).minimum;
  const tileCount = 2 ** geography.bounds.zoom;

  for (let row = 0; row < size; row++) {
    const latitude = geography.bounds.south
      + (geography.bounds.north - geography.bounds.south) * row / (size - 1);
    for (let column = 0; column < size; column++) {
      const longitude = geography.bounds.west
        + (geography.bounds.east - geography.bounds.west) * column / (size - 1);
      const [x, z] = project(geography, latitude, longitude);
      const elevation = grid[row]?.[column] ?? sampleElevation(geography, latitude, longitude);
      const tileX = (longitude + 180) / 360 * tileCount;
      const tileY = (1 - mercatorY(latitude) / Math.PI) / 2 * tileCount;
      positions.push(x, (elevation - low) * VERTICAL_UNITS_PER_METER, z);
      uvs.push(
        (tileX - geography.bounds.tile_x_min) / (geography.bounds.tile_x_max - geography.bounds.tile_x_min),
        (geography.bounds.tile_y_max - tileY) / (geography.bounds.tile_y_max - geography.bounds.tile_y_min),
      );
    }
  }

  for (let row = 0; row < size - 1; row++) {
    for (let column = 0; column < size - 1; column++) {
      const a = row * size + column;
      const b = a + 1;
      const c = a + size;
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }

  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

function useOpenStreetMapTexture(
  geography: CityGeography,
  onBasemapStatus?: (available: boolean) => void,
) {
  const [texture, setTexture] = useState<THREE.CanvasTexture | null>(null);
  const invalidate = useThree((state) => state.invalidate);

  useEffect(() => {
    const minX = geography.bounds.tile_x_min;
    const minY = geography.bounds.tile_y_min;
    const columns = geography.bounds.tile_x_max - minX;
    const rows = geography.bounds.tile_y_max - minY;
    const canvas = document.createElement("canvas");
    canvas.width = columns * 256;
    canvas.height = rows * 256;
    const context = canvas.getContext("2d");
    if (!context) return;
    context.fillStyle = "#e6e2d5";
    context.fillRect(0, 0, canvas.width, canvas.height);

    let remaining = columns * rows;
    let failed = false;
    let cancelled = false;
    let invalidateFrame = 0;
    const images: HTMLImageElement[] = [];
    const finish = () => {
      remaining -= 1;
      if (remaining === 0 && !cancelled) {
        onBasemapStatus?.(!failed);
        const nextTexture = new THREE.CanvasTexture(canvas);
        nextTexture.colorSpace = THREE.SRGBColorSpace;
        nextTexture.generateMipmaps = false;
        nextTexture.minFilter = THREE.LinearFilter;
        nextTexture.magFilter = THREE.LinearFilter;
        nextTexture.needsUpdate = true;
        setTexture(nextTexture);
        invalidateFrame = window.requestAnimationFrame(() => {
          if (!cancelled) invalidate();
        });
      }
    };
    for (let row = 0; row < rows; row++) {
      for (let column = 0; column < columns; column++) {
        const image = new Image();
        images.push(image);
        image.crossOrigin = "anonymous";
        image.onload = () => {
          if (cancelled) return;
          context.drawImage(image, column * 256, row * 256, 256, 256);
          finish();
        };
        image.onerror = () => {
          failed = true;
          finish();
        };
        image.src = `https://tile.openstreetmap.org/${geography.bounds.zoom}/${minX + column}/${minY + row}.png`;
      }
    }

    return () => {
      cancelled = true;
      window.cancelAnimationFrame(invalidateFrame);
      images.forEach((image) => { image.onload = null; image.onerror = null; });
    };
  }, [geography.bounds.tile_x_max, geography.bounds.tile_x_min, geography.bounds.tile_y_max,
    geography.bounds.tile_y_min, geography.bounds.zoom, invalidate, onBasemapStatus]);

  useEffect(() => () => texture?.dispose(), [texture]);
  return texture;
}

const Terrain = memo(function Terrain({
  geography,
  geometry,
  onBasemapStatus,
}: {
  geography: CityGeography;
  geometry: THREE.BufferGeometry;
  onBasemapStatus?: (available: boolean) => void;
}) {
  const texture = useOpenStreetMapTexture(geography, onBasemapStatus);
  const invalidate = useThree((state) => state.invalidate);

  return (
    <mesh geometry={geometry} receiveShadow dispose={null}>
      <meshStandardMaterial
        map={texture ?? undefined}
        color={texture ? "#e5e3d8" : "#a8b39f"}
        roughness={0.96}
        side={THREE.DoubleSide}
        onUpdate={(material) => {
          material.needsUpdate = true;
          invalidate();
        }}
      />
    </mesh>
  );
});

const SidewalkSurfaces = memo(function SidewalkSurfaces({
  geography,
  roads,
}: {
  geography: CityGeography;
  roads: GeographicFeature[];
}) {
  const features = useMemo(() => roads.filter((road) => {
    const highway = road.tags.highway ?? "";
    return !["footway", "path", "pedestrian", "steps"].includes(highway);
  }), [roads]);
  const geometry = useMemo(() => makeLinearSurfaceGeometry(
    geography,
    features,
    (feature) => roadWidthMeters(feature) + 1.1,
    0.045,
  ), [features, geography]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  if (!features.length) return null;
  return (
    <mesh geometry={geometry} receiveShadow>
      <meshStandardMaterial color="#a79f91" roughness={0.92} side={THREE.DoubleSide} />
    </mesh>
  );
});

const RoadMarkings = memo(function RoadMarkings({
  geography,
  roads,
}: {
  geography: CityGeography;
  roads: GeographicFeature[];
}) {
  const features = useMemo(() => roads.filter((road) =>
    ["motorway", "trunk", "primary", "secondary", "tertiary"].includes(road.tags.highway ?? ""),
  ), [roads]);
  const geometry = useMemo(() => makeLinearSurfaceGeometry(
    geography,
    features,
    () => 0.11,
    0.065,
  ), [features, geography]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  if (!features.length) return null;
  return (
    <mesh geometry={geometry}>
      <meshBasicMaterial color="#e9dfbc" side={THREE.DoubleSide} />
    </mesh>
  );
});

function makeLineGeometry(
  geography: CityGeography,
  features: GeographicFeature[],
  elevated = false,
) {
  const positions: number[] = [];
  features.forEach((feature) => feature.paths.forEach((path) => {
    for (let index = 1; index < path.length; index++) {
      const [lat1, lon1] = path[index - 1];
      const [lat2, lon2] = path[index];
      const [x1, z1] = project(geography, lat1, lon1);
      const [x2, z2] = project(geography, lat2, lon2);
      const y1 = terrainHeight(geography, lat1, lon1) + (elevated ? 0.04 : 0.025);
      const y2 = terrainHeight(geography, lat2, lon2) + (elevated ? 0.04 : 0.025);
      positions.push(x1, y1, z1, x2, y2, z2);
    }
  }));
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  return geometry;
}

const LineLayer = memo(function LineLayer({
  geography,
  features,
  color,
  elevated = false,
}: {
  geography: CityGeography;
  features: GeographicFeature[];
  color: string;
  elevated?: boolean;
}) {
  const geometry = useMemo(() => makeLineGeometry(geography, features, elevated), [features, geography, elevated]);
  const material = useMemo(() => new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.9 }), [color]);
  const line = useMemo(() => new THREE.LineSegments(geometry, material), [geometry, material]);
  useEffect(() => () => { geometry.dispose(); material.dispose(); }, [geometry, material]);
  return <primitive object={line} />;
});

function roadWidthMeters(feature: GeographicFeature) {
  const taggedWidth = Number.parseFloat(feature.tags.width ?? "");
  if (Number.isFinite(taggedWidth) && taggedWidth >= 2 && taggedWidth <= 50) return taggedWidth;
  const lanes = Number.parseInt(feature.tags.lanes ?? "", 10);
  if (Number.isFinite(lanes) && lanes > 0 && lanes <= 10) return lanes * 3.2;
  const widths: Record<string, number> = {
    motorway: 16,
    trunk: 13,
    primary: 11,
    secondary: 9,
    tertiary: 7,
    residential: 5.5,
    unclassified: 5,
    service: 3.5,
    footway: 1.8,
    path: 1.8,
    pedestrian: 4,
  };
  return widths[feature.tags.highway ?? ""] ?? 4;
}

function makeLinearSurfaceGeometry(
  geography: CityGeography,
  features: GeographicFeature[],
  widthFor: (feature: GeographicFeature) => number,
  verticalOffset: number,
) {
  const positions: number[] = [];
  const indices: number[] = [];
  features.forEach((feature) => feature.paths.forEach((path) => {
    if (path.length < 2) return;
    const points = path.map(([latitude, longitude]) => {
      const [x, z] = project(geography, latitude, longitude);
      const bridgeLift = feature.tags.bridge ? 0.16 : 0;
      return { x, z, y: terrainHeight(geography, latitude, longitude) + verticalOffset + bridgeLift };
    });
    const halfWidth = widthFor(feature) * HORIZONTAL_UNITS_PER_METER / 2;
    const start = positions.length / 3;
    points.forEach((point, index) => {
      const previous = points[Math.max(0, index - 1)];
      const next = points[Math.min(points.length - 1, index + 1)];
      let dx = next.x - previous.x;
      let dz = next.z - previous.z;
      const length = Math.hypot(dx, dz) || 1;
      dx /= length;
      dz /= length;
      let nx = dz;
      let nz = -dx;
      const segmentLength = index > 0 && index < points.length - 1
        ? Math.max(Math.hypot(point.x - previous.x, point.z - previous.z), Math.hypot(next.x - point.x, next.z - point.z))
        : length;
      const miterLimit = Math.min(2, segmentLength / Math.max(halfWidth, 0.0001));
      if (index > 0 && index < points.length - 1) {
        const crossX = point.z - previous.z;
        const crossZ = previous.x - point.x;
        const crossLength = Math.hypot(crossX, crossZ) || 1;
        const nextX = next.z - point.z;
        const nextZ = point.x - next.x;
        const nextLength = Math.hypot(nextX, nextZ) || 1;
        nx = crossX / crossLength + nextX / nextLength;
        nz = crossZ / crossLength + nextZ / nextLength;
        const miterLength = Math.hypot(nx, nz) || 1;
        nx /= miterLength;
        nz /= miterLength;
        const denominator = Math.max(0.5, Math.abs(nx * (crossX / crossLength) + nz * (crossZ / crossLength)));
        nx *= Math.min(miterLimit, 1 / denominator);
        nz *= Math.min(miterLimit, 1 / denominator);
      }
      positions.push(point.x + nx * halfWidth, point.y, point.z + nz * halfWidth);
      positions.push(point.x - nx * halfWidth, point.y, point.z - nz * halfWidth);
    });
    for (let index = 0; index < points.length - 1; index++) {
      const first = start + index * 2;
      indices.push(first, first + 1, first + 2, first + 1, first + 3, first + 2);
    }
  }));
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

const RoadSurfaceMesh = memo(function RoadSurfaceMesh({
  roadClass,
  layer,
  onRendererUpdate,
}: {
  roadClass: { id: string; color: string; geometry: THREE.BufferGeometry };
  layer: PolicyVisualLayer | null;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const material = useRef<THREE.MeshStandardMaterial>(null);
  return (
    <mesh geometry={roadClass.geometry} receiveShadow>
      <meshStandardMaterial ref={material} color={roadClass.color} roughness={0.96} side={THREE.DoubleSide} />
      {layer && (
        <PolicyMaterialResponse
          layer={layer}
          materialRef={material}
          baseColor={roadClass.color}
          colorMix={0.96}
          onRendererUpdate={onRendererUpdate}
        />
      )}
    </mesh>
  );
});

const RoadSurfaces = memo(function RoadSurfaces({
  geography,
  roads,
  layer,
  onRendererUpdate,
}: {
  geography: CityGeography;
  roads: GeographicFeature[];
  layer: PolicyVisualLayer | null;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const groups = useMemo(() => {
    const classes = [
      { id: "arterial", highways: ["motorway", "trunk", "primary"], color: "#85745e" },
      { id: "collector", highways: ["secondary", "tertiary"], color: "#77776d" },
      { id: "local", highways: ["residential", "unclassified", "living_street"], color: "#626e68" },
      { id: "access", highways: ["service", "footway", "path", "pedestrian"], color: "#8c877a" },
    ];
    const knownHighways = new Set(classes.flatMap((roadClass) => roadClass.highways));
    const allClasses = [...classes, { id: "other", highways: [], color: "#6d746d" }];
    return allClasses.map((roadClass) => {
      const features = roads.filter((road) => roadClass.id === "other"
        ? !knownHighways.has(road.tags.highway ?? "")
        : roadClass.highways.includes(road.tags.highway ?? ""));
      return {
        ...roadClass,
        geometry: makeLinearSurfaceGeometry(geography, features, roadWidthMeters, 0.055),
      };
    }).filter((roadClass) => roadClass.geometry.getAttribute("position").count > 0);
  }, [geography, roads]);
  useEffect(() => () => groups.forEach((roadClass) => roadClass.geometry.dispose()), [groups]);
  return (
    <group>
      {groups.map((roadClass) => (
        <RoadSurfaceMesh key={roadClass.id} roadClass={roadClass} layer={layer} onRendererUpdate={onRendererUpdate} />
      ))}
    </group>
  );
});

const WaterwaySurfaces = memo(function WaterwaySurfaces({
  geography,
  water,
  layer,
  onRendererUpdate,
}: {
  geography: CityGeography;
  water: GeographicFeature[];
  layer: PolicyVisualLayer | null;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const linearFeatures = useMemo(() => water.filter((feature) => {
    const path = feature.paths[0] ?? [];
    return path.length > 1 && (path[0][0] !== path[path.length - 1][0] || path[0][1] !== path[path.length - 1][1]);
  }), [water]);
  const geometry = useMemo(() => makeLinearSurfaceGeometry(
    geography,
    linearFeatures,
    (feature) => feature.tags.waterway === "river" ? 9 : feature.tags.waterway === "canal" ? 5 : 2.5,
    0.065,
  ), [geography, linearFeatures]);
  const material = useRef<THREE.MeshPhysicalMaterial>(null);
  useEffect(() => () => geometry.dispose(), [geometry]);
  if (!linearFeatures.length) return null;
  return (
    <mesh geometry={geometry} receiveShadow>
      <meshPhysicalMaterial
        ref={material}
        color="#247f9a"
        roughness={0.18}
        metalness={0.08}
        clearcoat={0.9}
        clearcoatRoughness={0.12}
        transparent
        opacity={0.88}
        side={THREE.DoubleSide}
      />
      <WaterSurfaceMotion materialRef={material} />
      {layer && (
        <PolicyMaterialResponse
          layer={layer}
          materialRef={material}
          baseColor="#328ca8"
          colorMix={0.9}
          onRendererUpdate={onRendererUpdate}
        />
      )}
    </mesh>
  );
});

function WaterSurfaceMotion({
  materialRef,
}: {
  materialRef: MutableRefObject<THREE.MeshPhysicalMaterial | null>;
}) {
  const invalidate = useThree((state) => state.invalidate);
  const elapsed = useRef(0);
  useFrame((_, delta) => {
    const material = materialRef.current;
    if (!material) return;
    elapsed.current += delta;
    const ripple = Math.sin(elapsed.current * 0.72);
    material.roughness = 0.18 + ripple * 0.014;
    material.clearcoat = 0.9 + Math.sin(elapsed.current * 0.41) * 0.035;
    material.opacity = 0.88 + ripple * 0.018;
    invalidate();
  });
  return null;
}

function makeAreaGeometry(geography: CityGeography, feature: GeographicFeature) {
  const ring = feature.paths[0] ?? [];
  if (ring.length < 4 || ring[0][0] !== ring[ring.length - 1][0] || ring[0][1] !== ring[ring.length - 1][1]) {
    return null;
  }
  const shape = new THREE.Shape();
  ring.slice(0, -1).forEach(([latitude, longitude], index) => {
    const [x, z] = project(geography, latitude, longitude);
    const shapeY = -z;
    if (index === 0) shape.moveTo(x, shapeY);
    else shape.lineTo(x, shapeY);
  });
  shape.closePath();
  const geometry = new THREE.ShapeGeometry(shape);
  geometry.rotateX(-Math.PI / 2);
  return geometry;
}

const AreaMesh = memo(function AreaMesh({
  geography,
  feature,
  vegetationLayer,
  waterLayer,
  onRendererUpdate,
}: {
  geography: CityGeography;
  feature: GeographicFeature;
  vegetationLayer: PolicyVisualLayer | null;
  waterLayer: PolicyVisualLayer | null;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const geometry = useMemo(() => makeAreaGeometry(geography, feature), [feature, geography]);
  const center = feature.paths[0]?.[0];
  const y = center ? terrainHeight(geography, center[0], center[1]) + 0.035 : 0.035;
  const color = feature.kind === "water" ? "#4c9fbd" : "#56825e";
  const layer = feature.kind === "water" ? waterLayer : vegetationLayer;
  const standardMaterial = useRef<THREE.MeshStandardMaterial>(null);
  const physicalMaterial = useRef<THREE.MeshPhysicalMaterial>(null);
  useEffect(() => () => geometry?.dispose(), [geometry]);
  if (!geometry) return null;
  return (
    <mesh geometry={geometry} position={[0, y, 0]} receiveShadow>
      {feature.kind === "water" ? (
        <>
          <meshPhysicalMaterial
            ref={physicalMaterial}
            color={color}
            roughness={0.16}
            clearcoat={0.9}
            clearcoatRoughness={0.1}
            transparent
            opacity={0.82}
            side={THREE.DoubleSide}
          />
          <WaterSurfaceMotion materialRef={physicalMaterial} />
        </>
      ) : (
        <meshStandardMaterial ref={standardMaterial} color={color} roughness={0.9} transparent opacity={0.92} side={THREE.DoubleSide} />
      )}
      {layer && (
        <PolicyMaterialResponse
          layer={layer}
          materialRef={feature.kind === "water" ? physicalMaterial : standardMaterial}
          baseColor={color}
          colorMix={0.9}
          onRendererUpdate={onRendererUpdate}
        />
      )}
    </mesh>
  );
});

function deterministicHash(value: string) {
  let hash = 0;
  for (let index = 0; index < value.length; index++) hash = (hash * 31 + value.charCodeAt(index)) | 0;
  return Math.abs(hash);
}

function buildingCategory(feature: GeographicFeature): "high-rise" | "mid-rise" | "commercial" | "residential" {
  const levels = Number.parseInt(feature.tags["building:levels"] ?? "", 10);
  const category = feature.tags.building ?? "";
  if (feature.height_m !== null && feature.height_m >= 25) return "high-rise";
  if (["highrise", "tower", "skyscraper"].includes(category) || levels >= 10) return "high-rise";
  if (category === "apartments" || (Number.isFinite(levels) && levels >= 5)) return "mid-rise";
  if (["commercial", "office", "retail", "industrial", "warehouse"].includes(category)) return "commercial";
  return "residential";
}

function illustrativeBuildingHeight(feature: GeographicFeature) {
  const hash = deterministicHash(feature.id);
  switch (buildingCategory(feature)) {
    case "high-rise": return 24 + (hash % 18);
    case "mid-rise": return 12 + (hash % 9);
    case "commercial": return 8 + (hash % 8);
    default: return 4.5 + (hash % 7) * 0.65;
  }
}

function buildingHeight(feature: GeographicFeature) {
  return feature.height_m ?? illustrativeBuildingHeight(feature);
}

function makeBuildingGeometry(geography: CityGeography, feature: GeographicFeature) {
  const ring = feature.paths[0] ?? [];
  if (ring.length < 4 || ring[0][0] !== ring[ring.length - 1][0] || ring[0][1] !== ring[ring.length - 1][1]) {
    return null;
  }
  const shape = new THREE.Shape();
  ring.slice(0, -1).forEach(([latitude, longitude], index) => {
    const [x, z] = project(geography, latitude, longitude);
    if (index === 0) shape.moveTo(x, -z);
    else shape.lineTo(x, -z);
  });
  shape.closePath();
  const height = buildingHeight(feature);
  const geometry = new THREE.ExtrudeGeometry(shape, { depth: height * VERTICAL_UNITS_PER_METER, bevelEnabled: false });
  geometry.rotateX(-Math.PI / 2);
  return geometry;
}

function buildingColor(feature: GeographicFeature) {
  const category = feature.tags.building;
  const hash = deterministicHash(feature.id);
  const palettes: Record<string, string[]> = {
    industrial: ["#747c7c", "#838c89", "#687778"],
    commercial: ["#b89372", "#c0a182", "#9f7d63"],
    residential: ["#c6bdac", "#b7b4a9", "#d1c8b7", "#b9ad9c"],
    civic: ["#c6b59f", "#d2c1a9", "#b7aa96"],
  };
  const palette = category === "industrial" || category === "warehouse"
    ? palettes.industrial
    : category === "commercial" || category === "retail" || category === "office"
      ? palettes.commercial
      : category === "religious" || category === "civic"
        ? palettes.civic
        : palettes.residential;
  return new THREE.Color(palette[hash % palette.length]);
}

function makeBuildingsGeometry(geography: CityGeography, features: GeographicFeature[]) {
  const geometries: THREE.BufferGeometry[] = [];
  features.slice(0, 6000).forEach((feature) => {
    const geometry = makeBuildingGeometry(geography, feature);
    if (!geometry) return;
    const point = feature.paths[0]?.[0];
    if (point) geometry.translate(0, terrainHeight(geography, point[0], point[1]), 0);
    const positions = geometry.getAttribute("position");
    const vertexColor = buildingColor(feature);
    const hash = deterministicHash(feature.id);
    vertexColor.multiplyScalar(0.9 + (Math.abs(hash) % 20) / 100);
    const colors = new Float32Array(positions.count * 3);
    for (let index = 0; index < positions.count; index++) vertexColor.toArray(colors, index * 3);
    geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
    geometries.push(geometry);
  });
  if (!geometries.length) return null;
  const merged = mergeGeometries(geometries, false);
  geometries.forEach((geometry) => geometry.dispose());
  return merged;
}

function buildingDetailSubset(features: GeographicFeature[], detail: number) {
  const stride = detail >= 2 ? 1 : detail === 1 ? 2 : 4;
  if (stride === 1) return features;
  return features.filter((feature) => {
    const hash = deterministicHash(feature.id);
    return Math.abs(hash) % stride === 0;
  });
}

function implementationProgress(
  implementation: PolicyVisualEffectSet["implementation"],
  interventionIds: ReadonlySet<string>,
) {
  const selected = implementation.filter((item) => interventionIds.has(item.intervention_id));
  const progressValues = selected
    .filter((item) => item.planned_quantity > 0)
    .map((item) => THREE.MathUtils.clamp(item.cumulative_quantity / item.planned_quantity, 0, 1));
  if (!progressValues.length) return 0;
  return progressValues.reduce((total, value) => total + value, 0) / progressValues.length;
}

function animateInstanceCount(
  meshes: THREE.InstancedMesh[],
  target: number,
  invalidate: () => void,
  onComplete?: () => void,
) {
  const state = { count: meshes[0]?.count ?? target };
  const tween = gsap.to(state, {
    count: target,
    duration: 0.38,
    ease: "power2.out",
    onUpdate: () => {
      const count = Math.round(state.count);
      meshes.forEach((mesh) => { mesh.count = count; });
      invalidate();
    },
    onComplete: () => {
      meshes.forEach((mesh) => { mesh.count = target; });
      invalidate();
      onComplete?.();
    },
  });
  return () => { tween.kill(); };
}

const Buildings = memo(function Buildings({ geography, features }: {
  geography: CityGeography;
  features: GeographicFeature[];
}) {
  const geometry = useMemo(() => makeBuildingsGeometry(geography, features), [features, geography]);
  useEffect(() => () => geometry?.dispose(), [geometry]);
  if (!geometry) return null;
  return (
    <mesh geometry={geometry} castShadow receiveShadow>
      <meshStandardMaterial vertexColors roughness={0.82} metalness={0.02} />
    </mesh>
  );
});

interface BuildingDetailData {
  x: number;
  z: number;
  ground: number;
  width: number;
  depth: number;
  height: number;
  hash: number;
  category: ReturnType<typeof buildingCategory>;
}

function buildingDetailData(geography: CityGeography, features: GeographicFeature[]) {
  return features.flatMap((feature) => {
    const ring = feature.paths[0] ?? [];
    if (ring.length < 4) return [];
    const projected = ring.slice(0, -1).map(([latitude, longitude]) => project(geography, latitude, longitude));
    if (!projected.length) return [];
    const xs = projected.map(([x]) => x);
    const zs = projected.map(([, z]) => z);
    const width = Math.max(...xs) - Math.min(...xs);
    const depth = Math.max(...zs) - Math.min(...zs);
    const latitude = ring.reduce((sum, point) => sum + point[0], 0) / ring.length;
    const longitude = ring.reduce((sum, point) => sum + point[1], 0) / ring.length;
    const [x, z] = project(geography, latitude, longitude);
    return [{
      x,
      z,
      ground: terrainHeight(geography, latitude, longitude),
      width,
      depth,
      height: buildingHeight(feature),
      hash: deterministicHash(feature.id),
      category: buildingCategory(feature),
    }];
  });
}

function buildingWindowInstances(data: BuildingDetailData[]) {
  const instances: { x: number; y: number; z: number; rotation: number }[] = [];
  data.forEach((building) => {
    const floors = THREE.MathUtils.clamp(Math.round(building.height / 3), 2, 12);
    const offset = ((building.hash % 5) - 2) * 0.08;
    for (let floor = 0; floor < floors; floor++) {
      const y = building.ground + (floor + 0.55) * 0.3;
      instances.push(
        { x: building.x + building.width * offset, y, z: building.z - building.depth / 2 - 0.002, rotation: 0 },
        { x: building.x + building.width * offset, y, z: building.z + building.depth / 2 + 0.002, rotation: 0 },
        { x: building.x - building.width / 2 - 0.002, y, z: building.z + building.depth * offset, rotation: Math.PI / 2 },
        { x: building.x + building.width / 2 + 0.002, y, z: building.z + building.depth * offset, rotation: Math.PI / 2 },
      );
    }
  });
  return instances;
}

const BuildingWindows = memo(function BuildingWindows({
  geography,
  features,
}: {
  geography: CityGeography;
  features: GeographicFeature[];
}) {
  const meshRef = useRef<THREE.InstancedMesh>(null);
  const data = useMemo(() => buildingDetailData(geography, features), [features, geography]);
  const windows = useMemo(() => buildingWindowInstances(data), [data]);

  useEffect(() => {
    const mesh = meshRef.current;
    if (!mesh) return;
    const transform = new THREE.Object3D();
    windows.forEach((window, index) => {
      transform.position.set(window.x, window.y, window.z);
      transform.rotation.set(0, window.rotation, 0);
      transform.scale.setScalar(1);
      transform.updateMatrix();
      mesh.setMatrixAt(index, transform.matrix);
    });
    mesh.instanceMatrix.needsUpdate = true;
  }, [windows]);

  if (!windows.length) return null;
  return (
    <instancedMesh ref={meshRef} args={[undefined, undefined, windows.length]} renderOrder={2}>
      <boxGeometry args={[0.035, 0.016, 0.004]} />
      <meshPhysicalMaterial color="#77aaba" roughness={0.24} metalness={0.38} clearcoat={0.55} />
    </instancedMesh>
  );
});

const BuildingRoofDetails = memo(function BuildingRoofDetails({
  geography,
  features,
}: {
  geography: CityGeography;
  features: GeographicFeature[];
}) {
  const meshRef = useRef<THREE.InstancedMesh>(null);
  const data = useMemo(() => buildingDetailData(geography, features), [features, geography]);
  const roofs = useMemo(() => data.filter((building) => building.width > 0.018 && building.depth > 0.018), [data]);

  useEffect(() => {
    const mesh = meshRef.current;
    if (!mesh) return;
    const transform = new THREE.Object3D();
    roofs.forEach((building, index) => {
      transform.position.set(
        building.x + (building.hash % 5 - 2) * building.width * 0.08,
        building.ground + building.height * VERTICAL_UNITS_PER_METER + 0.014,
        building.z + (building.hash % 7 - 3) * building.depth * 0.08,
      );
      transform.rotation.set(0, (building.hash % 180) * Math.PI / 180, 0);
      transform.scale.set(
        Math.min(2.4, Math.max(0.45, building.width / 0.08)),
        building.category === "high-rise" ? 1.7 : 1,
        Math.min(2.4, Math.max(0.45, building.depth / 0.08)),
      );
      transform.updateMatrix();
      mesh.setMatrixAt(index, transform.matrix);
    });
    mesh.instanceMatrix.needsUpdate = true;
  }, [roofs]);

  if (!roofs.length) return null;
  return (
    <instancedMesh ref={meshRef} args={[undefined, undefined, roofs.length]} castShadow>
      <boxGeometry args={[0.03, 0.018, 0.03]} />
      <meshStandardMaterial color="#75817f" roughness={0.72} metalness={0.16} />
    </instancedMesh>
  );
});

function rooftopSolarPanels(geography: CityGeography, features: GeographicFeature[]) {
  const buildings = features.filter((feature) => feature.kind === "building");
  // Solar is a city-scale policy layer. Keep enough representative arrays in
  // view to make gradual buildout legible at overview zoom.
  const capacity = Math.min(1200, Math.ceil(buildings.length * 0.2));
  return buildings.map((feature) => {
    const ring = feature.paths[0] ?? [];
    const vertices = ring.length > 1 ? ring.slice(0, -1) : ring;
    if (!vertices.length) return null;
    const latitude = vertices.reduce((sum, point) => sum + point[0], 0) / vertices.length;
    const longitude = vertices.reduce((sum, point) => sum + point[1], 0) / vertices.length;
    const projectedVertices = vertices.map(([lat, lon]) => project(geography, lat, lon));
    const [x, z] = project(geography, latitude, longitude);
    const width = Math.max(...projectedVertices.map(([pointX]) => pointX))
      - Math.min(...projectedVertices.map(([pointX]) => pointX));
    const depth = Math.max(...projectedVertices.map(([, pointZ]) => pointZ))
      - Math.min(...projectedVertices.map(([, pointZ]) => pointZ));
    let longestLength = 0;
    let rotation = 0;
    projectedVertices.forEach((point, index) => {
      const next = projectedVertices[(index + 1) % projectedVertices.length];
      const dx = next[0] - point[0];
      const dz = next[1] - point[1];
      const length = Math.hypot(dx, dz);
      if (length > longestLength) {
        longestLength = length;
        rotation = Math.atan2(dx, dz);
      }
    });
    const height = feature.height_m ?? illustrativeBuildingHeight(feature);
    let hash = 0;
    for (let index = 0; index < feature.id.length; index++) hash = (hash * 31 + feature.id.charCodeAt(index)) | 0;
    return {
      hash: Math.abs(hash),
      x,
      z,
      y: terrainHeight(geography, latitude, longitude) + height * VERTICAL_UNITS_PER_METER + 0.012,
      width: Math.min(0.055, width * 0.65),
      depth: Math.min(0.032, depth * 0.65),
      rotation,
    };
  }).filter((panel): panel is NonNullable<typeof panel> => panel !== null)
    .sort((left, right) => left.hash - right.hash)
    .slice(0, capacity);
}

function RooftopSolarEvolution({
  geography,
  features,
  progress,
  selectedYear,
  onRendererUpdate,
}: {
  geography: CityGeography;
  features: GeographicFeature[];
  progress: number;
  selectedYear: number;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const [visibleCount, setVisibleCount] = useState(0);
  const invalidate = useThree((state) => state.invalidate);
  const panels = useMemo(() => rooftopSolarPanels(geography, features), [features, geography]);
  const transforms = useMemo<InterventionAssetTransform[]>(() => panels.map((panel) => ({
    // panel.y already includes a small roof clearance. The GLB brackets extend
    // 0.015 scene units below its origin, so keep the array resting on the roof.
    position: [panel.x, panel.y + 0.003, panel.z],
    rotation: [0, panel.rotation, 0],
    // Arrays are illustrative rooftop markers; make them large enough to read
    // at the city camera while capping their footprint to avoid spanning roofs.
    scale: [Math.min(panel.width / 0.116 * 1.15, 0.68), 1, Math.min(panel.depth / 0.074 * 1.15, 0.68)],
  })), [panels]);
  useEffect(() => {
    const target = Math.round(transforms.length * progress);
    // The timeline supplies cumulative annual quantities. Apply that quantity
    // directly so short timeline ticks cannot repeatedly cancel an animation.
    setVisibleCount(target);
    invalidate();
    const report = (transitionSettled: boolean) => onRendererUpdate?.({
      layerId: "rooftop_features",
      selectedYear,
      normalizedIntensity: progress,
      appliedIntensity: progress,
      objectUpdated: true,
      transitionSettled,
    });
    report(true);
  }, [invalidate, onRendererUpdate, progress, selectedYear, transforms.length]);

  if (!transforms.length) return null;
  return (
    <SolarArrayInstances transforms={transforms} visibleCount={visibleCount} />
  );
}

function PolicyTreeEvolution({
  geography,
  features,
  progress,
  selectedYear,
  startYear,
  deadlineYear,
  onRendererUpdate,
}: {
  geography: CityGeography;
  features: GeographicFeature[];
  progress: number;
  selectedYear: number;
  startYear: number;
  deadlineYear: number;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const [visibleCount, setVisibleCount] = useState(0);
  const invalidate = useThree((state) => state.invalidate);
  const sites = useMemo(
    () => getPolicyTreePositions(geography, features),
    [features, geography],
  );
  const activeCount = Math.round(sites.length * progress);
  const treeTransforms = useMemo(() => {
    const buildoutYears = Math.max(1, deadlineYear - startYear);
    return sites.map((site, index) => {
      const deploymentFraction = (index + 0.5) / Math.max(1, sites.length);
      const deploymentYear = startYear + deploymentFraction * buildoutYears;
      const age = Math.max(0, selectedYear - deploymentYear);
      const growth = Math.min(1, age / 3);
      const scale = site.scale * (0.8 + growth * 0.2);
      const stage = age <= 0 ? "sapling" : age < 1 ? "young" : age < 3 ? "medium" : "mature";
      const [x, z] = project(geography, site.latitude, site.longitude);
      const ground = terrainHeight(geography, site.latitude, site.longitude);
      return {
        sourceIndex: index,
        stage,
        transform: {
          position: [x, ground, z] as [number, number, number],
          rotation: [0, ((index * 47) % 180) * Math.PI / 180, 0] as [number, number, number],
          scale,
          phase: index * 0.37,
        },
      };
    });
  }, [deadlineYear, geography, selectedYear, sites, startYear]);
  const treeStageTransforms = useMemo(() => {
    const result: Record<"sapling" | "young" | "medium" | "mature", InterventionAssetTransform[]> = {
      sapling: [],
      young: [],
      medium: [],
      mature: [],
    };
    treeTransforms.forEach((item) => result[item.stage].push(item.transform));
    return result;
  }, [treeTransforms]);
  useEffect(() => {
    const report = (transitionSettled: boolean) => onRendererUpdate?.({
      layerId: "vegetation_coverage",
      selectedYear,
      normalizedIntensity: progress,
      appliedIntensity: progress,
      objectUpdated: true,
      transitionSettled,
    });
    setVisibleCount(activeCount);
    invalidate();
    report(true);
  }, [activeCount, invalidate, onRendererUpdate, progress, selectedYear]);

  if (!sites.length) return null;
  return (
    <group>
      {(["sapling", "young", "medium", "mature"] as const).map((stage) => {
        const stageItems = treeStageTransforms[stage];
        const stageVisibleCount = treeTransforms.filter(
          (item) => item.stage === stage && item.sourceIndex < visibleCount,
        ).length;
        if (!stageItems.length) return null;
        return (
          <TreeAssetInstances
            key={stage}
            stage={stage}
            transforms={stageItems}
            visibleCount={stageVisibleCount}
          />
        );
      })}
    </group>
  );
}

function mappedRoadRoute(geography: CityGeography, roads: GeographicFeature[]) {
  const candidates = roads
    .filter((road) => ["primary", "secondary", "tertiary", "residential"].includes(road.tags.highway ?? ""))
    .flatMap((road) => road.paths)
    .filter((path) => path.length > 1)
    .sort((left, right) => right.length - left.length);
  const points = candidates[0]?.map(([latitude, longitude]) => {
    const [x, z] = project(geography, latitude, longitude);
    return { x, z, y: terrainHeight(geography, latitude, longitude) };
  }) ?? [];
  const lengths: number[] = [];
  let totalLength = 0;
  for (let index = 0; index < points.length - 1; index++) {
    totalLength += Math.hypot(points[index + 1].x - points[index].x, points[index + 1].z - points[index].z);
    lengths.push(totalLength);
  }
  return { points, lengths, totalLength };
}

function mappedRoadRoutes(geography: CityGeography, roads: GeographicFeature[]) {
  return roads
    .filter((road) => ["primary", "secondary", "tertiary", "residential"].includes(road.tags.highway ?? ""))
    .flatMap((road) => road.paths)
    .filter((path) => path.length > 1)
    .map((path) => {
      const points = path.map(([latitude, longitude]) => {
        const [x, z] = project(geography, latitude, longitude);
        return { x, z, y: terrainHeight(geography, latitude, longitude) };
      });
      const lengths: number[] = [];
      let totalLength = 0;
      for (let index = 0; index < points.length - 1; index++) {
        totalLength += Math.hypot(points[index + 1].x - points[index].x, points[index + 1].z - points[index].z);
        lengths.push(totalLength);
      }
      return { points, lengths, totalLength };
    })
    .filter((route) => route.totalLength > 0.3)
    .sort((left, right) => right.totalLength - left.totalLength)
    .slice(0, 64);
}

function roadRouteTransform(
  route: ReturnType<typeof mappedRoadRoutes>[number],
  distance: number,
  reverse: boolean,
): InterventionAssetTransform | null {
  const boundedDistance = THREE.MathUtils.clamp(distance, 0, route.totalLength);
  const segment = route.lengths.findIndex((end) => end >= boundedDistance);
  const segmentIndex = Math.max(0, Math.min(segment < 0 ? route.lengths.length - 1 : segment, route.lengths.length - 1));
  const segmentStart = segmentIndex === 0 ? 0 : route.lengths[segmentIndex - 1];
  const segmentEnd = route.lengths[segmentIndex];
  const fraction = (boundedDistance - segmentStart) / Math.max(1e-6, segmentEnd - segmentStart);
  const start = route.points[segmentIndex];
  const end = route.points[segmentIndex + 1];
  if (!start || !end) return null;
  const dx = end.x - start.x;
  const dz = end.z - start.z;
  return {
    position: [
      start.x + dx * fraction,
      start.y + (end.y - start.y) * fraction + 0.048,
      start.z + dz * fraction,
    ],
    rotation: [0, Math.atan2(dx, dz) + (reverse ? Math.PI : 0), 0],
    scale: 1,
  };
}

function PolicyTransitEvolution({
  geography,
  roads,
  progress,
  selectedYear,
  onRendererUpdate,
}: {
  geography: CityGeography;
  roads: GeographicFeature[];
  progress: number;
  selectedYear: number;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const [visibleCount, setVisibleCount] = useState(0);
  const [busTransforms, setBusTransforms] = useState<InterventionAssetTransform[]>([]);
  const elapsedRef = useRef(0);
  const frameUpdateRef = useRef(0);
  const invalidate = useThree((state) => state.invalidate);
  const busCapacity = 8;
  const activeBuses = Math.round(busCapacity * progress);
  const routes = useMemo(() => mappedRoadRoutes(geography, roads), [geography, roads]);
  useFrame((_, delta) => {
    if (activeBuses === 0 || !routes.length) return;
    elapsedRef.current += delta;
    frameUpdateRef.current += delta;
    if (frameUpdateRef.current < 0.08) {
      invalidate();
      return;
    }
    frameUpdateRef.current = 0;

    // Each bus follows a different mapped street and reverses at its end. The
    // route assignment advances over time so the fleet covers the road network.
    const routeShift = Math.floor(elapsedRef.current / 35);
    const nextTransforms = Array.from({ length: activeBuses }, (_, index) => {
      const routeIndex = (Math.floor((index * routes.length) / activeBuses) + routeShift) % routes.length;
      const route = routes[routeIndex];
      const cycle = ((elapsedRef.current / 24 + index / activeBuses) % 2 + 2) % 2;
      const reverse = cycle >= 1;
      const fraction = reverse ? 2 - cycle : cycle;
      return roadRouteTransform(route, route.totalLength * fraction, reverse);
    }).filter((transform): transform is InterventionAssetTransform => transform !== null);
    setBusTransforms(nextTransforms);
    invalidate();
  });
  useEffect(() => {
    const report = (transitionSettled: boolean) => onRendererUpdate?.({
      layerId: "transport_infrastructure",
      selectedYear,
      normalizedIntensity: progress,
      appliedIntensity: progress,
      objectUpdated: true,
      transitionSettled,
    });
    setVisibleCount(activeBuses);
    if (activeBuses === 0) setBusTransforms([]);
    invalidate();
    report(true);
  }, [activeBuses, invalidate, onRendererUpdate, progress, selectedYear]);

  if (!routes.length) return null;
  return (
    <BusAssetInstances transforms={busTransforms} visibleCount={visibleCount} />
  );
}

function evChargingPositions(geography: CityGeography, roads: GeographicFeature[]) {
  const candidates = roads
    .filter((road) => ["primary", "secondary", "tertiary", "residential"].includes(road.tags.highway ?? ""))
    .flatMap((road) => road.paths)
    .filter((path) => path.length > 1)
    .sort((left, right) => right.length - left.length);
  const positions: InterventionAssetTransform[] = [];
  // Charging stations represent the visible footprint of an EV adoption
  // policy; enough stations are needed to read at city and district zoom.
  const capacity = Math.min(32, candidates.length);
  const selectedPaths = Array.from({ length: Math.min(capacity, candidates.length) }, (_, index) =>
    candidates[Math.floor(index * candidates.length / Math.min(capacity, candidates.length))],
  );
  selectedPaths.forEach((path, index) => {
    const pointIndex = Math.min(path.length - 1, Math.max(1, Math.round((index + 1) * path.length / (capacity + 1))));
    const point = path[pointIndex];
    const previous = path[Math.max(0, pointIndex - 1)];
    const next = path[Math.min(path.length - 1, pointIndex + 1)];
    const [x, z] = project(geography, point[0], point[1]);
    const [previousX, previousZ] = project(geography, previous[0], previous[1]);
    const [nextX, nextZ] = project(geography, next[0], next[1]);
    const dx = nextX - previousX;
    const dz = nextZ - previousZ;
    const length = Math.hypot(dx, dz) || 1;
    const side = index % 2 === 0 ? 1 : -1;
    const offset = 0.018 * side;
    positions.push({
      position: [
        x + (-dz / length) * offset,
        terrainHeight(geography, point[0], point[1]) + 0.07,
        z + (dx / length) * offset,
      ],
      rotation: [0, Math.atan2(dx, dz), 0],
      scale: 2,
    });
  });
  return positions;
}

function EVChargingEvolution({
  geography,
  roads,
  progress,
}: {
  geography: CityGeography;
  roads: GeographicFeature[];
  progress: number;
}) {
  const [visibleCount, setVisibleCount] = useState(0);
  const invalidate = useThree((state) => state.invalidate);
  const transforms = useMemo(() => evChargingPositions(geography, roads), [geography, roads]);
  const targetCount = Math.round(transforms.length * progress);

  useEffect(() => {
    setVisibleCount(targetCount);
    invalidate();
  }, [invalidate, targetCount]);

  if (!transforms.length) return null;
  return <ChargingStationInstances transforms={transforms} visibleCount={visibleCount} />;
}

interface TreePosition {
  latitude: number;
  longitude: number;
  scale: number;
}

function pointInRing(latitude: number, longitude: number, ring: [number, number][]) {
  let inside = false;
  for (let index = 0, previous = ring.length - 1; index < ring.length; previous = index, index++) {
    const [currentLat, currentLon] = ring[index];
    const [previousLat, previousLon] = ring[previous];
    const intersects = ((currentLat > latitude) !== (previousLat > latitude))
      && longitude < (previousLon - currentLon) * (latitude - currentLat)
        / (previousLat - currentLat) + currentLon;
    if (intersects) inside = !inside;
  }
  return inside;
}

function getTreePositions(geography: CityGeography, features: GeographicFeature[]) {
  const mapped = features.filter((feature) => feature.kind === "tree").flatMap((feature) => {
    const point = feature.paths[0]?.[0];
    return point ? [{ latitude: point[0], longitude: point[1], scale: 0.8 }] : [];
  });
  const illustrative: TreePosition[] = [];
  const step = 0.0001;
  const greenAreas = features.filter((feature) => feature.kind === "green");
  for (let areaIndex = 0; areaIndex < greenAreas.length && illustrative.length < 260; areaIndex++) {
    const ring = greenAreas[areaIndex].paths[0] ?? [];
    if (ring.length < 4 || ring[0][0] !== ring[ring.length - 1][0] || ring[0][1] !== ring[ring.length - 1][1]) continue;
    const latitudes = ring.map((point) => point[0]);
    const longitudes = ring.map((point) => point[1]);
    const south = Math.min(...latitudes);
    const north = Math.max(...latitudes);
    const west = Math.min(...longitudes);
    const east = Math.max(...longitudes);
    let row = 0;
    for (let latitude = south + step / 2; latitude < north && illustrative.length < 260; latitude += step, row++) {
      const offset = row % 2 ? step / 2 : 0;
      for (let longitude = west + step / 2 + offset; longitude < east && illustrative.length < 260; longitude += step) {
        if (!pointInRing(latitude, longitude, ring)) continue;
        illustrative.push({ latitude, longitude, scale: 0.7 + ((row * 17 + areaIndex * 13) % 7) * 0.08 });
      }
    }
  }
  return { mapped, illustrative };
}

function getPolicyTreePositions(geography: CityGeography, features: GeographicFeature[]): TreePosition[] {
  const positions: TreePosition[] = [];
  const capacity = 700;
  const minSpacingMeters = 7;
  const existing = getTreePositions(geography, features);
  const occupiedTrees = [...existing.mapped, ...existing.illustrative];
  const isClear = (latitude: number, longitude: number) => {
    return occupiedTrees.every((tree) => {
      const northMeters = (latitude - tree.latitude) * 110540;
      const eastMeters = (longitude - tree.longitude) * 111320
        * Math.cos(THREE.MathUtils.degToRad(latitude));
      return northMeters * northMeters + eastMeters * eastMeters >= minSpacingMeters ** 2;
    });
  };
  const addTree = (latitude: number, longitude: number, seed: number) => {
    if (!isClear(latitude, longitude)) return;
    const tree = { latitude, longitude, scale: 0.72 + (Math.abs(seed) % 8) * 0.06 };
    positions.push(tree);
    occupiedTrees.push(tree);
  };
  const step = 0.0001;
  const greenAreas = features.filter((feature) => feature.kind === "green");
  for (let areaIndex = 0; areaIndex < greenAreas.length && positions.length < capacity; areaIndex++) {
    const ring = greenAreas[areaIndex].paths[0] ?? [];
    if (ring.length < 4) continue;
    const latitudes = ring.map((point) => point[0]);
    const longitudes = ring.map((point) => point[1]);
    const south = Math.min(...latitudes);
    const north = Math.max(...latitudes);
    const west = Math.min(...longitudes);
    const east = Math.max(...longitudes);
    let row = 0;
    for (let latitude = south + step * 0.31; latitude < north && positions.length < capacity; latitude += step, row++) {
      const offset = row % 2 ? step * 0.43 : 0;
      for (let longitude = west + step * 0.67 + offset; longitude < east && positions.length < capacity; longitude += step) {
        if (!pointInRing(latitude, longitude, ring)) continue;
        addTree(latitude, longitude, row * 37 + areaIndex * 19 + positions.length * 13);
      }
    }
  }

  // Fill out a city-wide planting layer along mapped streets as well as parks.
  // These are representative policy sites, spaced away from existing mapped
  // and illustrative trees so new planting reads as added canopy.
  const streets = features.filter((feature) => feature.kind === "road"
    && ["primary", "secondary", "tertiary", "residential", "living_street", "service", "unclassified"]
      .includes(feature.tags.highway ?? ""));
  let roadIndex = 0;
  for (const road of streets) {
    for (const path of road.paths) {
      if (positions.length >= capacity) break;
      if (path.length < 2) continue;
      const pointIndex = Math.floor((path.length - 1) / 2);
      const point = path[pointIndex];
      const previous = path[Math.max(0, pointIndex - 1)];
      const next = path[Math.min(path.length - 1, pointIndex + 1)];
      const [pointX, pointZ] = project(geography, point[0], point[1]);
      const [previousX, previousZ] = project(geography, previous[0], previous[1]);
      const [nextX, nextZ] = project(geography, next[0], next[1]);
      const dx = nextX - previousX;
      const dz = nextZ - previousZ;
      const length = Math.hypot(dx, dz);
      if (length <= 0) continue;
      const side = roadIndex % 2 ? -1 : 1;
      const x = pointX - dz / length * 0.035 * side;
      const z = pointZ + dx / length * 0.035 * side;
      const centerLatitude = (geography.bounds.north + geography.bounds.south) / 2;
      const centerLongitude = (geography.bounds.east + geography.bounds.west) / 2;
      const latitude = centerLatitude - z / HORIZONTAL_UNITS_PER_METER / 110540;
      const longitude = centerLongitude + x / (HORIZONTAL_UNITS_PER_METER * 111320
        * Math.cos(THREE.MathUtils.degToRad(centerLatitude)));
      addTree(latitude, longitude, roadIndex * 31 + path.length);
      roadIndex++;
    }
  }
  return positions;
}

interface CanopyTransform {
  x: number;
  z: number;
  ground: number;
  scale: number;
}

function TreeCanopyEvolution({
  meshRef,
  transforms,
  layer,
  onRendererUpdate,
}: {
  meshRef: MutableRefObject<THREE.InstancedMesh | null>;
  transforms: CanopyTransform[];
  layer: PolicyVisualLayer;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const invalidate = useThree((state) => state.invalidate);
  const intensity = useRef(0);
  const matrix = useMemo(() => new THREE.Object3D(), []);
  const reportPending = useRef(true);
  const settledReportPending = useRef(true);
  const targetIntensity = layer.normalizedIntensity ?? 0;

  useEffect(() => {
    reportPending.current = true;
    settledReportPending.current = true;
    invalidate();
  }, [invalidate, layer.id, layer.normalizedIntensity, layer.selectedYear]);

  useFrame((_, delta) => {
    const mesh = meshRef.current;
    if (!mesh) return;
    const nextIntensity = THREE.MathUtils.damp(intensity.current, targetIntensity, 4, delta);
    const intensityChanged = Math.abs(nextIntensity - intensity.current) > 0.001;
    const transitionSettled = !intensityChanged;
    intensity.current = nextIntensity;

    if (intensityChanged) {
      transforms.forEach((tree, index) => {
        const canopyScale = tree.scale * (1 + nextIntensity * 0.5);
        matrix.position.set(tree.x, tree.ground + 0.36 * tree.scale, tree.z);
        matrix.scale.setScalar(canopyScale * 12);
        matrix.updateMatrix();
        mesh.setMatrixAt(index, matrix.matrix);
      });
      mesh.instanceMatrix.needsUpdate = true;
    }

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

const TreeModels = memo(function TreeModels({
  geography,
  features,
  vegetationLayer,
  onRendererUpdate,
}: {
  geography: CityGeography;
  features: GeographicFeature[];
  vegetationLayer: PolicyVisualLayer | null;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const trees = useMemo(() => getTreePositions(geography, features), [features, geography]);
  const mappedTransforms = useMemo(() => trees.mapped.map((tree, index) => {
    const [x, z] = project(geography, tree.latitude, tree.longitude);
    return {
      position: [x, terrainHeight(geography, tree.latitude, tree.longitude), z] as [number, number, number],
      rotation: [0, ((tree.latitude * 10000) % 180) * Math.PI / 180, 0] as [number, number, number],
      scale: tree.scale,
      phase: index * 0.31,
    };
  }), [geography, trees.mapped]);
  const illustrativeTransforms = useMemo(() => trees.illustrative.map((tree, index) => {
    const [x, z] = project(geography, tree.latitude, tree.longitude);
    return {
      position: [x, terrainHeight(geography, tree.latitude, tree.longitude), z] as [number, number, number],
      rotation: [0, ((tree.longitude * 10000) % 180) * Math.PI / 180, 0] as [number, number, number],
      scale: tree.scale,
      phase: index * 0.29,
    };
  }), [geography, trees.illustrative]);

  if (!mappedTransforms.length && !illustrativeTransforms.length) return null;
  return (
    <group>
      {mappedTransforms.length > 0 && (
        <TreeAssetInstances stage="mature" transforms={mappedTransforms} visibleCount={mappedTransforms.length} />
      )}
      {illustrativeTransforms.length > 0 && (
        <TreeAssetInstances stage="medium" transforms={illustrativeTransforms} visibleCount={illustrativeTransforms.length} />
      )}
    </group>
  );
});

export interface FutureCameraActions {
  reset: () => void;
  zoomIn: () => void;
  zoomOut: () => void;
  overview: () => void;
  district: () => void;
  street: () => void;
  focus: (kind: FutureCameraFocus) => void;
}

export type FutureCameraFocus = "solar" | "tree" | "transport" | "ev";

function InitialCanvasRender() {
  const invalidate = useThree((state) => state.invalidate);

  useEffect(() => {
    const timer = window.setTimeout(invalidate, 100);
    const renderWhenVisible = () => {
      if (!document.hidden) invalidate();
    };
    document.addEventListener("visibilitychange", renderWhenVisible);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", renderWhenVisible);
    };
  }, [invalidate]);

  return null;
}

function CinematicPostprocessing() {
  return (
    <EffectComposer multisampling={0} enableNormalPass>
      <SSAO
        samples={8}
        rings={4}
        intensity={0.34}
        radius={0.06}
        worldDistanceThreshold={0.2}
        worldDistanceFalloff={0.08}
        worldProximityThreshold={0.02}
        worldProximityFalloff={0.02}
      />
      <Bloom intensity={0.18} luminanceThreshold={0.88} luminanceSmoothing={0.18} mipmapBlur />
      <Vignette eskil={false} offset={0.22} darkness={0.28} />
    </EffectComposer>
  );
}

function CityGeographyScene({
  geography,
  onBasemapStatus,
  policyEffectSet,
  onCameraActions,
  onRendererUpdate,
}: {
  geography: CityGeography;
  onBasemapStatus?: (available: boolean) => void;
  policyEffectSet: PolicyVisualEffectSet | null;
  onCameraActions?: (actions: FutureCameraActions | null) => void;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
}) {
  const features = geography.features;
  const buildings = useMemo(() => features.filter((feature) => feature.kind === "building"), [features]);
  const roads = useMemo(() => features.filter((feature) => feature.kind === "road"), [features]);
  const boundaries = useMemo(() => features.filter((feature) => feature.kind === "boundary"), [features]);
  const water = useMemo(() => features.filter((feature) => feature.kind === "water"), [features]);
  const areas = useMemo(
    () => features.filter((feature) => feature.kind === "green" || feature.kind === "water"),
    [features],
  );
  const centerLatitude = (geography.bounds.north + geography.bounds.south) / 2;
  const width = (geography.bounds.east - geography.bounds.west) * 111320
    * Math.cos(THREE.MathUtils.degToRad(centerLatitude))
    * HORIZONTAL_UNITS_PER_METER;
  const height = (mercatorY(geography.bounds.north) - mercatorY(geography.bounds.south))
    * 6378137 * HORIZONTAL_UNITS_PER_METER;
  const cameraDistance = Math.max(width, height) * 0.95;
  const terrainGeometry = useMemo(() => makeTerrainGeometry(geography), [geography]);
  const implementation = policyEffectSet?.implementation ?? [];
  const solarProgress = implementationProgress(implementation, new Set(["solar_expansion"]));
  const treeProgress = implementationProgress(implementation, new Set(["urban_tree_planting", "reforestation", "habitat_restoration", "tree_plantation"]));
  const transitProgress = implementationProgress(implementation, new Set(["public_transport"]));
  const evProgress = implementationProgress(implementation, new Set(["ev_adoption"]));
  const controlsRef = useRef<OrbitControlsImpl>(null);
  const cameraTweenRef = useRef<ReturnType<typeof gsap.to> | null>(null);
  const [buildingDetail, setBuildingDetail] = useState(0);
  const { camera, invalidate } = useThree();
  const visibleBuildings = useMemo(() => buildingDetailSubset(buildings, buildingDetail), [buildings, buildingDetail]);
  const overviewTarget = useMemo(() => new THREE.Vector3(0, cameraDistance * 0.02, 0), [cameraDistance]);
  const overviewPosition = useMemo(() => new THREE.Vector3(
    cameraDistance * 0.62 * INITIAL_CAMERA_DISTANCE_SCALE,
    cameraDistance * 0.92 * INITIAL_CAMERA_DISTANCE_SCALE,
    cameraDistance * 0.72 * INITIAL_CAMERA_DISTANCE_SCALE,
  ), [cameraDistance]);
  const districtTarget = useMemo(() => new THREE.Vector3(0, cameraDistance * 0.025, 0), [cameraDistance]);
  const districtPosition = useMemo(() => new THREE.Vector3(
    cameraDistance * 0.38,
    cameraDistance * 0.42,
    cameraDistance * 0.38,
  ), [cameraDistance]);
  const streetTarget = useMemo(() => new THREE.Vector3(0, cameraDistance * 0.12, 0), [cameraDistance]);
  const streetPosition = useMemo(() => new THREE.Vector3(
    cameraDistance * 0.24,
    cameraDistance * 0.64,
    cameraDistance * 0.28,
  ), [cameraDistance]);
  const focusTargets = useMemo(() => {
    const solar = rooftopSolarPanels(geography, buildings)[0];
    const tree = getPolicyTreePositions(geography, features)[0];
    const route = mappedRoadRoute(geography, roads);
    const ev = evChargingPositions(geography, roads)[0];
    return {
      solar: solar ? [solar.x, solar.y, solar.z] as [number, number, number] : null,
      tree: tree ? (() => {
        const [x, z] = project(geography, tree.latitude, tree.longitude);
        return [x, terrainHeight(geography, tree.latitude, tree.longitude) + 0.02, z] as [number, number, number];
      })() : null,
      transport: route.points[0]
        ? [route.points[0].x, route.points[0].y + 0.05, route.points[0].z] as [number, number, number]
        : null,
      ev: ev ? ev.position : null,
    };
  }, [buildings, features, geography, roads]);

  useFrame(() => {
    const target = controlsRef.current?.target;
    if (!target) return;
    const relativeDistance = camera.position.distanceTo(target) / cameraDistance;
    const nextDetail = relativeDistance < 0.3 ? 2 : relativeDistance < 0.55 ? 1 : 0;
    setBuildingDetail((current) => current === nextDetail ? current : nextDetail);
  });

  const setCameraImmediate = useCallback((position: THREE.Vector3, target: THREE.Vector3) => {
    camera.position.copy(position);
    camera.lookAt(target);
    if (controlsRef.current) {
      controlsRef.current.target.copy(target);
      controlsRef.current.update();
    }
    invalidate();
  }, [camera, invalidate]);
  const transitionCamera = useCallback((
    position: THREE.Vector3,
    target: THREE.Vector3,
    duration = 1.15,
  ) => {
    cameraTweenRef.current?.kill();
    const state = {
      px: camera.position.x,
      py: camera.position.y,
      pz: camera.position.z,
      tx: controlsRef.current?.target.x ?? target.x,
      ty: controlsRef.current?.target.y ?? target.y,
      tz: controlsRef.current?.target.z ?? target.z,
    };
    cameraTweenRef.current = gsap.to(state, {
      px: position.x,
      py: position.y,
      pz: position.z,
      tx: target.x,
      ty: target.y,
      tz: target.z,
      duration,
      ease: "power2.inOut",
      onUpdate: () => {
        camera.position.set(state.px, state.py, state.pz);
        if (controlsRef.current) {
          controlsRef.current.target.set(state.tx, state.ty, state.tz);
          controlsRef.current.update();
        }
        camera.lookAt(state.tx, state.ty, state.tz);
        invalidate();
      },
      onComplete: () => {
        cameraTweenRef.current = null;
        invalidate();
      },
    });
  }, [camera, invalidate]);
  const overview = useCallback(() => {
    transitionCamera(overviewPosition, overviewTarget);
  }, [overviewPosition, overviewTarget, transitionCamera]);
  const resetCamera = useCallback(() => overview(), [overview]);
  const district = useCallback(() => {
    transitionCamera(districtPosition, districtTarget);
  }, [districtPosition, districtTarget, transitionCamera]);
  const street = useCallback(() => {
    transitionCamera(streetPosition, streetTarget, 1.05);
  }, [streetPosition, streetTarget, transitionCamera]);
  const focusIntervention = useCallback((kind: FutureCameraFocus) => {
    const point = focusTargets[kind];
    if (!point) return;
    const target = new THREE.Vector3(...point);
    const focusDistance = Math.max(3.4, Math.min(cameraDistance * 0.2, 8));
    const offset = new THREE.Vector3(
      focusDistance * 0.55,
      focusDistance * 0.85,
      focusDistance * 0.55,
    );
    transitionCamera(target.clone().add(offset), target, 1.2);
  }, [cameraDistance, focusTargets, transitionCamera]);
  const zoomCamera = useCallback((scale: number) => {
    cameraTweenRef.current?.kill();
    cameraTweenRef.current = null;
    const target = controlsRef.current?.target ?? new THREE.Vector3(0, cameraDistance * 0.02, 0);
    const offset = camera.position.clone().sub(target).multiplyScalar(scale);
    const nextDistance = THREE.MathUtils.clamp(
      offset.length(),
      Math.max(3, cameraDistance * 0.08),
      cameraDistance * 2.5,
    );
    offset.setLength(nextDistance);
    camera.position.copy(target).add(offset);
    controlsRef.current?.update();
    invalidate();
  }, [camera, cameraDistance, invalidate]);
  const zoomIn = useCallback(() => zoomCamera(0.82), [zoomCamera]);
  const zoomOut = useCallback(() => zoomCamera(1.22), [zoomCamera]);

  useEffect(() => {
    setCameraImmediate(overviewPosition, overviewTarget);
  }, [overviewPosition, overviewTarget, setCameraImmediate]);

  useEffect(() => {
    onCameraActions?.({
      reset: resetCamera,
      zoomIn,
      zoomOut,
      overview,
      district,
      street,
      focus: focusIntervention,
    });
    return () => onCameraActions?.(null);
  }, [district, focusIntervention, onCameraActions, overview, resetCamera, street, zoomIn, zoomOut]);
  useEffect(() => () => {
    cameraTweenRef.current?.kill();
  }, []);
  useEffect(() => () => terrainGeometry.dispose(), [terrainGeometry]);

  return (
    <>
      <color attach="background" args={["#dce7e1"]} />
      <fog attach="fog" args={["#dce7e1", cameraDistance * 0.65, cameraDistance * 2.8]} />
      <hemisphereLight args={["#f4f8f5", "#59655b", 1.32]} />
      <ambientLight intensity={0.18} />
      <directionalLight
        position={[30, 70, 40]}
        intensity={2.05}
        castShadow
        shadow-mapSize-width={2048}
        shadow-mapSize-height={2048}
        shadow-bias={-0.00012}
        shadow-radius={4}
      />
      <Terrain geography={geography} geometry={terrainGeometry} onBasemapStatus={onBasemapStatus} />
      {areas.map((feature) => (
        <AreaMesh
          key={feature.id}
          geography={geography}
          feature={feature}
          vegetationLayer={null}
          waterLayer={null}
          onRendererUpdate={onRendererUpdate}
        />
      ))}
      <WaterwaySurfaces geography={geography} water={water} layer={null} onRendererUpdate={onRendererUpdate} />
      <SidewalkSurfaces geography={geography} roads={roads} />
      <RoadSurfaces geography={geography} roads={roads} layer={null} onRendererUpdate={onRendererUpdate} />
      <RoadMarkings geography={geography} roads={roads} />
      <LineLayer geography={geography} features={boundaries} color="#c44c51" />
      <Buildings geography={geography} features={visibleBuildings} />
      {buildingDetail >= 2 && (
        <>
          <BuildingWindows geography={geography} features={visibleBuildings} />
          <BuildingRoofDetails geography={geography} features={visibleBuildings} />
        </>
      )}
      {implementation.some((item) => item.intervention_id === "solar_expansion") && (
        <RooftopSolarEvolution
          geography={geography}
          features={buildings}
          progress={solarProgress}
          selectedYear={policyEffectSet?.selectedYear ?? 0}
          onRendererUpdate={onRendererUpdate}
        />
      )}
      {implementation.some((item) => ["urban_tree_planting", "reforestation", "habitat_restoration", "tree_plantation"].includes(item.intervention_id)) && policyEffectSet && (
        <PolicyTreeEvolution
          geography={geography}
          features={features}
          progress={treeProgress}
          selectedYear={policyEffectSet.selectedYear}
          startYear={policyEffectSet.startYear}
          deadlineYear={policyEffectSet.deadlineYear}
          onRendererUpdate={onRendererUpdate}
        />
      )}
      {implementation.some((item) => item.intervention_id === "public_transport") && (
        <PolicyTransitEvolution
          geography={geography}
          roads={roads}
          progress={transitProgress}
          selectedYear={policyEffectSet?.selectedYear ?? 0}
          onRendererUpdate={onRendererUpdate}
        />
      )}
      {implementation.some((item) => item.intervention_id === "ev_adoption") && (
        <EVChargingEvolution geography={geography} roads={roads} progress={evProgress} />
      )}
      <TreeModels
        geography={geography}
        features={features}
        vegetationLayer={null}
        onRendererUpdate={onRendererUpdate}
      />
      <OrbitControls
        ref={controlsRef}
        target={[0, cameraDistance * 0.02, 0]}
        onStart={() => {
          cameraTweenRef.current?.kill();
          cameraTweenRef.current = null;
        }}
        enablePan
        enableZoom
        enableRotate
        enableDamping
        dampingFactor={0.08}
        minDistance={Math.max(3, cameraDistance * 0.08)}
        maxDistance={cameraDistance * 2.5}
        maxPolarAngle={Math.PI / 2.08}
      />
    </>
  );
}

export default function DigitalTwinScene({
  data,
  year,
  impactLines,
  onBasemapStatus,
  canvasRef,
  policyEffectSet = null,
  onCameraActions,
  onRendererUpdate,
  showImpactHud = true,
}: {
  data: CityGeography;
  year: number;
  impactLines: string[];
  onBasemapStatus?: (available: boolean) => void;
  canvasRef?: (canvas: HTMLCanvasElement | null) => void;
  policyEffectSet?: PolicyVisualEffectSet | null;
  onCameraActions?: (actions: FutureCameraActions | null) => void;
  onRendererUpdate?: (update: PolicyRendererUpdate) => void;
  showImpactHud?: boolean;
}) {
  return (
    <Canvas
      dpr={[1, 1.5]}
      frameloop="demand"
      shadows
      gl={{ antialias: true, preserveDrawingBuffer: true, powerPreference: "high-performance" }}
      onCreated={({ gl }) => {
        gl.toneMapping = THREE.ACESFilmicToneMapping;
        gl.toneMappingExposure = 1.04;
        gl.outputColorSpace = THREE.SRGBColorSpace;
        gl.shadowMap.type = THREE.PCFSoftShadowMap;
        canvasRef?.(gl.domElement);
      }}
    >
      <InitialCanvasRender />
      <CinematicPostprocessing />
      <CityGeographyScene
        geography={data}
        onBasemapStatus={onBasemapStatus}
        policyEffectSet={policyEffectSet}
        onCameraActions={onCameraActions}
        onRendererUpdate={onRendererUpdate}
      />
      {showImpactHud && <ImpactHud geography={data} year={year} lines={impactLines} />}
    </Canvas>
  );
}

function ImpactHud({
  geography,
  year,
  lines,
}: {
  geography: CityGeography;
  year: number;
  lines: string[];
}) {
  const { camera } = useThree();
  const canvas = useMemo(() => {
    const element = document.createElement("canvas");
    element.width = 768;
    element.height = 256;
    return element;
  }, []);
  const texture = useMemo(() => {
    const value = new THREE.CanvasTexture(canvas);
    value.colorSpace = THREE.SRGBColorSpace;
    return value;
  }, [canvas]);
  const material = useMemo(() => new THREE.SpriteMaterial({
    map: texture,
    transparent: true,
    depthTest: false,
    depthWrite: false,
  }), [texture]);
  const sprite = useMemo(() => new THREE.Sprite(material), [material]);
  const centerLatitude = (geography.bounds.north + geography.bounds.south) / 2;
  const width = (geography.bounds.east - geography.bounds.west) * 111320
    * Math.cos(THREE.MathUtils.degToRad(centerLatitude)) * HORIZONTAL_UNITS_PER_METER;
  const depth = (mercatorY(geography.bounds.north) - mercatorY(geography.bounds.south))
    * 6378137 * HORIZONTAL_UNITS_PER_METER;
  const distance = Math.max(width, depth) * 0.95;

  useEffect(() => {
    const context = canvas.getContext("2d");
    if (!context) return;
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = "rgba(10, 20, 28, 0.92)";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.strokeStyle = "rgba(105, 207, 165, 0.8)";
    context.lineWidth = 3;
    context.strokeRect(2, 2, canvas.width - 4, canvas.height - 4);
    context.fillStyle = "#b5f1d8";
    context.font = "bold 30px sans-serif";
    context.fillText(`CITY-WIDE MODELED IMPACT · ${year}`, 22, 46);
    context.fillStyle = "#e3ece8";
    context.font = "24px sans-serif";
    const visibleLines = lines.length ? lines.slice(0, 3) : ["No modeled indicator values for this year"];
    visibleLines.forEach((line, index) => context.fillText(line, 22, 94 + index * 44, canvas.width - 44));
    context.fillStyle = "#f3c58f";
    context.font = "bold 19px sans-serif";
    context.fillText("CITY-LEVEL AGGREGATE · NOT A FACILITY LOCATION", 22, 236);
    texture.needsUpdate = true;
  }, [canvas, lines, texture, year]);

  useEffect(() => {
    sprite.position.set(distance * 0.14, distance * 0.2, -distance * 0.7);
    sprite.scale.set(distance * 0.44, distance * 0.17, 1);
    sprite.renderOrder = 1000;
    camera.add(sprite);
    return () => { camera.remove(sprite); };
  }, [camera, distance, sprite]);

  useEffect(() => () => {
    texture.dispose();
    material.dispose();
  }, [material, texture]);

  return null;
}
