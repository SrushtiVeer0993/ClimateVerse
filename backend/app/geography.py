"""Live, open geographic data for the city digital twin."""
import asyncio
import json
import logging
import math
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx


logger = logging.getLogger(__name__)

OVERPASS_URL = os.getenv(
    "CLIMATEVERSE_OVERPASS_URL",
    "https://overpass-api.de/api/interpreter",
)
OVERPASS_FALLBACK_URLS = (
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OSM_MAP_URL = "https://api.openstreetmap.org/api/0.6/map"
OSM_CACHE_FILE = os.getenv(
    "CLIMATEVERSE_OSM_CACHE_FILE",
    str(Path(__file__).resolve().parents[1] / "geography_data" / "pune-kasba-peth.osm"),
)
ELEVATION_URL = "https://api.opentopodata.org/v1/srtm90m"
OSM_TILE_ZOOM = 14
TERRAIN_GRID_SIZE = 10
CACHE_SECONDS = 12 * 60 * 60
PUNE_PROTOTYPE_BOUNDS = {
    "south": 18.511,
    "west": 73.846,
    "north": 18.528,
    "east": 73.866,
}
CACHE_DIRECTORY = Path(os.getenv(
    "CLIMATEVERSE_GEOGRAPHY_CACHE_DIR",
    str(Path(__file__).resolve().parents[1] / "data" / "geography-cache"),
))
_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_cache_locks: Dict[str, asyncio.Lock] = {}


def _tile_xy(latitude: float, longitude: float, zoom: int) -> Tuple[int, int]:
    count = 2 ** zoom
    x = int((longitude + 180.0) / 360.0 * count)
    lat_rad = math.radians(latitude)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * count)
    return x, y


def _tile_latitude(y: int, zoom: int) -> float:
    value = math.pi * (1.0 - 2.0 * y / (2 ** zoom))
    return math.degrees(math.atan(math.sinh(value)))


def _viewport(latitude: float, longitude: float) -> Dict[str, float]:
    if 18.0 <= latitude <= 19.0 and 73.0 <= longitude <= 74.0:
        south, west, north, east = (
            PUNE_PROTOTYPE_BOUNDS["south"],
            PUNE_PROTOTYPE_BOUNDS["west"],
            PUNE_PROTOTYPE_BOUNDS["north"],
            PUNE_PROTOTYPE_BOUNDS["east"],
        )
    else:
        tile_x, tile_y = _tile_xy(latitude, longitude, OSM_TILE_ZOOM)
        x_min, x_max = tile_x - 1, tile_x + 2
        y_min, y_max = tile_y - 1, tile_y + 2
        count = 2 ** OSM_TILE_ZOOM
        return {
            "south": _tile_latitude(y_max, OSM_TILE_ZOOM),
            "west": x_min / count * 360.0 - 180.0,
            "north": _tile_latitude(y_min, OSM_TILE_ZOOM),
            "east": x_max / count * 360.0 - 180.0,
            "zoom": OSM_TILE_ZOOM,
            "tile_x_min": x_min,
            "tile_x_max": x_max,
            "tile_y_min": y_min,
            "tile_y_max": y_max,
        }

    x_min, _ = _tile_xy((south + north) / 2, west, OSM_TILE_ZOOM)
    x_max, _ = _tile_xy((south + north) / 2, east, OSM_TILE_ZOOM)
    _, y_min = _tile_xy(north, (west + east) / 2, OSM_TILE_ZOOM)
    _, y_max = _tile_xy(south, (west + east) / 2, OSM_TILE_ZOOM)
    x_max += 1
    y_max += 1
    count = 2 ** OSM_TILE_ZOOM
    return {
        "south": south,
        "west": west,
        "north": north,
        "east": east,
        "zoom": OSM_TILE_ZOOM,
        "tile_x_min": x_min,
        "tile_x_max": x_max,
        "tile_y_min": y_min,
        "tile_y_max": y_max,
    }


def _overpass_query(name: str, bounds: Dict[str, float], latitude: float, longitude: float) -> str:
    view_bbox = f'{bounds["south"]},{bounds["west"]},{bounds["north"]},{bounds["east"]}'
    return f"""[out:json][timeout:20];
(
  way["building"]({view_bbox});
  way["highway"]({view_bbox});
  way["waterway"]({view_bbox});
  way["natural"~"water|wood|scrub"]({view_bbox});
  way["landuse"~"forest|grass|meadow|park|reservoir|recreation_ground"]({view_bbox});
  way["leisure"="park"]({view_bbox});
  node["natural"="tree"]({view_bbox});
);
out tags geom;"""


def _kind(tags: Dict[str, Any]) -> Optional[str]:
    if tags.get("natural") == "tree":
        return "tree"
    if tags.get("building"):
        return "building"
    if tags.get("highway"):
        return "road"
    if tags.get("waterway") or tags.get("natural") == "water":
        return "water"
    if (
        tags.get("natural") in {"wood", "scrub"}
        or tags.get("landuse") in {"forest", "grass", "meadow", "park", "recreation_ground"}
        or tags.get("leisure") == "park"
    ):
        return "green"
    return None


def _building_height(tags: Dict[str, Any]) -> Tuple[Optional[float], str]:
    raw_height = str(tags.get("height", "")).strip().lower()
    match = re.match(r"^(\d+(?:\.\d+)?)\s*(?:m|meter|metre)?$", raw_height)
    if match:
        height = float(match.group(1))
        if 1 <= height <= 300:
            return height, "osm_height"

    raw_levels = str(tags.get("building:levels", "")).strip()
    levels = re.match(r"^(\d+(?:\.\d+)?)$", raw_levels)
    if levels:
        height = float(levels.group(1)) * 3.0
        if 1 <= height <= 300:
            return height, "estimated_from_osm_levels"
    return None, "footprint_only"


def _coordinates(geometry: Any) -> List[List[float]]:
    if not isinstance(geometry, list):
        return []
    return [
        [float(point["lat"]), float(point["lon"])]
        for point in geometry
        if isinstance(point, dict) and "lat" in point and "lon" in point
    ]


def _osm_map_features(content: bytes, city_name: str) -> List[Dict[str, Any]]:
    if content.lstrip().startswith(b"{"):
        payload = json.loads(content)
        nodes: Dict[int, List[float]] = {}
        elements: List[Dict[str, Any]] = []
        for element in payload.get("elements", []):
            tags = element.get("tags") or {}
            if element.get("type") == "node":
                nodes[int(element["id"])] = [float(element["lat"]), float(element["lon"])]
                if _kind(tags) == "tree":
                    elements.append(element)
            elif element.get("type") == "way" and _kind(tags) is not None:
                geometry = [
                    {"lat": nodes[node_id][0], "lon": nodes[node_id][1]}
                    for node_id in element.get("nodes", [])
                    if node_id in nodes
                ]
                elements.append({**element, "geometry": geometry})
        return _features(elements, city_name)

    root = ET.fromstring(content)
    nodes: Dict[str, List[float]] = {}
    elements: List[Dict[str, Any]] = []
    for node in root.findall("node"):
        node_id = node.get("id")
        if not node_id:
            continue
        tags = {tag.get("k", ""): tag.get("v", "") for tag in node.findall("tag")}
        if _kind(tags) == "tree":
            elements.append({
                "type": "node",
                "id": node_id,
                "lat": node.get("lat"),
                "lon": node.get("lon"),
                "tags": tags,
            })
        nodes[node_id] = [float(node.get("lat", "0")), float(node.get("lon", "0"))]

    for way in root.findall("way"):
        tags = {tag.get("k", ""): tag.get("v", "") for tag in way.findall("tag")}
        if _kind(tags) is None:
            continue
        geometry = [
            {"lat": nodes[ref][0], "lon": nodes[ref][1]}
            for ref in (nd.get("ref", "") for nd in way.findall("nd"))
            if ref in nodes
        ]
        elements.append({
            "type": "way",
            "id": way.get("id"),
            "tags": tags,
            "geometry": geometry,
        })
    return _features(elements, city_name)


def _osm_extract_covers(content: bytes, bounds: Dict[str, float]) -> bool:
    try:
        if content.lstrip().startswith(b"{"):
            source_bounds = json.loads(content).get("bounds", {})
            south = float(source_bounds["minlat"])
            west = float(source_bounds["minlon"])
            north = float(source_bounds["maxlat"])
            east = float(source_bounds["maxlon"])
        else:
            source_bounds = ET.fromstring(content).find("bounds")
            if source_bounds is None:
                return False
            south = float(source_bounds.attrib["minlat"])
            west = float(source_bounds.attrib["minlon"])
            north = float(source_bounds.attrib["maxlat"])
            east = float(source_bounds.attrib["maxlon"])
    except (KeyError, TypeError, ValueError, ET.ParseError):
        return False
    tolerance = 0.00001
    return (
        south <= bounds["south"] + tolerance
        and west <= bounds["west"] + tolerance
        and north >= bounds["north"] - tolerance
        and east >= bounds["east"] - tolerance
    )


def _features(elements: List[Dict[str, Any]], city_name: str) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    boundary_name = city_name.casefold()

    for element in elements:
        tags = element.get("tags") or {}
        element_type = element.get("type")
        if element_type == "relation" and tags.get("boundary") == "administrative":
            name = str(tags.get("name", "")).casefold()
            is_city_boundary = name == boundary_name or name.startswith(
                f"{boundary_name} municipal"
            ) or name == f"{boundary_name} city"
            if not is_city_boundary:
                continue
            for member in element.get("members", []):
                points = _coordinates(member.get("geometry"))
                if len(points) < 2:
                    continue
                result.append({
                    "id": f'{element_type}/{element.get("id")}/{member.get("ref", "")}',
                    "kind": "boundary",
                    "name": tags.get("name", city_name),
                    "tags": {"admin_level": str(tags["admin_level"])} if tags.get("admin_level") else {},
                    "paths": [points],
                    "height_m": None,
                    "height_source": "not_applicable",
                })
            continue

        kind = _kind(tags)
        if kind is None:
            continue
        points = _coordinates(element.get("geometry"))
        if not points and element_type == "node" and "lat" in element and "lon" in element:
            points = [[float(element["lat"]), float(element["lon"])]]
        if len(points) < 2:
            if kind != "tree" or not points:
                continue
        height_m, height_source = _building_height(tags) if kind == "building" else (None, "not_applicable")
        result.append({
            "id": f'{element_type}/{element.get("id")}',
            "kind": kind,
            "name": tags.get("name") or tags.get("ref"),
            "tags": {
                key: tags[key]
                for key in (
                    "highway", "building", "building:levels", "height", "natural",
                    "landuse", "waterway", "leisure", "width", "lanes", "surface",
                )
                if key in tags
            },
            "paths": [points],
            "height_m": height_m,
            "height_source": height_source,
        })
    return result


async def _load_osm(
    client: httpx.AsyncClient,
    name: str,
    bounds: Dict[str, float],
    latitude: float,
    longitude: float,
) -> Tuple[List[Dict[str, Any]], Optional[str], bool, bool, str]:
    if OSM_CACHE_FILE:
        try:
            local_extract = Path(OSM_CACHE_FILE).read_bytes()
            if _osm_extract_covers(local_extract, bounds):
                features = _osm_map_features(local_extract, name)
                return features, None, True, False, "local OSM extract"
        except (OSError, ET.ParseError, ValueError):
            logger.warning("Configured local OSM extract could not be loaded: %s", OSM_CACHE_FILE)

    query = _overpass_query(name, bounds, latitude, longitude)
    endpoints = list(dict.fromkeys((OVERPASS_URL, *OVERPASS_FALLBACK_URLS)))
    errors: List[str] = []
    partial_features: List[Dict[str, Any]] = []
    for endpoint in endpoints:
        for attempt in range(2):
            try:
                response = await client.post(endpoint, data={"data": query})
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                detail = str(exc).strip() or type(exc).__name__
                errors.append(f"{endpoint}: {detail}")
                logger.warning("OpenStreetMap Overpass request failed at %s: %s", endpoint, detail)
                if attempt == 0:
                    await asyncio.sleep(0.5 * (2 ** attempt))
                continue

            if not isinstance(payload, dict):
                errors.append(f"{endpoint}: unexpected response")
                break
            elements = payload.get("elements")
            if not isinstance(elements, list):
                errors.append(f"{endpoint}: unexpected response")
                break
            features = _features(elements, name)
            remark = payload.get("remark")
            if not remark:
                return features, "; ".join(errors) or None, True, False, "Overpass API"
            errors.append(f"{endpoint}: {remark}")
            logger.warning("OpenStreetMap Overpass response was partial at %s: %s", endpoint, remark)
            if features:
                partial_features = features
            if attempt == 0:
                await asyncio.sleep(0.5 * (2 ** attempt))

    if OSM_CACHE_FILE:
        try:
            local_extract = Path(OSM_CACHE_FILE).read_bytes()
            if not _osm_extract_covers(local_extract, bounds):
                errors.append(f"{OSM_CACHE_FILE}: extract does not cover the selected prototype bounds")
            else:
                features = _osm_map_features(local_extract, name)
                return features, "; ".join(errors) or None, True, False, "local OSM extract"
        except (OSError, ET.ParseError, ValueError) as exc:
            errors.append(f"{OSM_CACHE_FILE}: {str(exc).strip() or type(exc).__name__}")

    for attempt in range(2):
        try:
            response = await client.get(
                OSM_MAP_URL,
                params={
                    "bbox": ",".join(str(bounds[key]) for key in ("west", "south", "east", "north")),
                },
                headers={"Accept": "application/xml"},
            )
            response.raise_for_status()
            features = _osm_map_features(response.content, name)
            detail = "; ".join(errors) or None
            return features, detail, True, False, "OpenStreetMap Map API"
        except (httpx.HTTPError, ET.ParseError, ValueError) as exc:
            detail = str(exc).strip() or type(exc).__name__
            errors.append(f"{OSM_MAP_URL}: {detail}")
            logger.warning("OpenStreetMap Map API fallback failed: %s", detail)
            if attempt == 0:
                await asyncio.sleep(0.5 * (2 ** attempt))

    if partial_features:
        return partial_features, "; ".join(errors), True, True, "Overpass API (partial response)"
    return [], "; ".join(errors) or "OpenStreetMap services returned no data.", False, False, "unavailable"


async def _load_elevation(
    client: httpx.AsyncClient,
    bounds: Dict[str, float],
) -> Tuple[List[List[Optional[float]]], Optional[str]]:
    size = TERRAIN_GRID_SIZE
    locations = [
        (bounds["south"] + (bounds["north"] - bounds["south"]) * row / (size - 1),
         bounds["west"] + (bounds["east"] - bounds["west"]) * column / (size - 1))
        for row in range(size)
        for column in range(size)
    ]
    elevations: List[Optional[float]] = [None] * len(locations)

    async def load_batch(start: int, batch: List[Tuple[float, float]]) -> Optional[str]:
        value = "|".join(f"{lat:.6f},{lng:.6f}" for lat, lng in batch)
        try:
            response = await client.get(ELEVATION_URL, params={"locations": value})
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("SRTM elevation request failed: %s", exc)
            return str(exc)

        rows = payload.get("results")
        if not isinstance(rows, list) or len(rows) != len(batch):
            return "OpenTopoData returned an incomplete elevation grid."
        for offset, row in enumerate(rows):
            value = row.get("elevation") if isinstance(row, dict) else None
            elevations[start + offset] = float(value) if isinstance(value, (int, float)) else None
        return None

    tasks = [
        load_batch(start, locations[start:start + 100])
        for start in range(0, len(locations), 100)
    ]
    errors = [error for error in await asyncio.gather(*tasks) if error]
    grid = [
        elevations[row * size:(row + 1) * size]
        for row in range(size)
    ]
    return grid, "; ".join(errors) if errors else None


async def get_city_geography(city: Any) -> Dict[str, Any]:
    city_key = str(city.id)
    cached = _cache.get(city_key)
    if cached and cached[0] > time.monotonic():
        return cached[1]

    lock = _cache_locks.setdefault(city_key, asyncio.Lock())
    async with lock:
        cached = _cache.get(city_key)
        if cached and cached[0] > time.monotonic():
            return cached[1]

        bounds = _viewport(float(city.latitude), float(city.longitude))
        city_slug = re.sub(r"[^a-z0-9]+", "-", city.name.casefold()).strip("-") or "city"
        cache_key = f"{city_slug}-{bounds['south']:.3f}-{bounds['west']:.3f}"
        cache_path = CACHE_DIRECTORY / f"{cache_key}.json"
        disk_cache = _read_cache(cache_path, city.id, city.name, bounds)
        timeout = httpx.Timeout(25.0, connect=7.0)
        headers = {
            "User-Agent": "ClimateVerse/1.0 (open-source city climate visualization)",
            "Accept": "application/json, application/xml;q=0.9,*/*;q=0.8",
        }
        async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
            osm_result, elevation_result = await asyncio.gather(
                _load_osm(client, city.name, bounds, float(city.latitude), float(city.longitude)),
                _load_elevation(client, bounds),
            )
        features, osm_error, osm_available, osm_partial, osm_method = osm_result
        elevations, elevation_error = elevation_result

        if not osm_available and disk_cache:
            cached_result = disk_cache["data"]
            cached_result["city"] = {"id": city.id, "name": city.name}
            cached_result["sources"]["osm"]["cached"] = True
            cached_result["sources"]["osm"]["error"] = osm_error
            cached_result["sources"]["terrain"]["cached"] = True
            cached_result["limitations"].append(
                f"Using the locally cached OpenStreetMap extract from {disk_cache['cached_at']}; it may be out of date."
            )
            _cache[city_key] = (time.monotonic() + CACHE_SECONDS, cached_result)
            return cached_result

        counts = {
            kind: sum(1 for feature in features if feature["kind"] == kind)
            for kind in ("building", "road", "water", "green", "tree", "boundary")
        }
        height_counts = {
            source: sum(1 for feature in features if feature["kind"] == "building" and feature["height_source"] == source)
            for source in ("osm_height", "estimated_from_osm_levels", "footprint_only")
        }
        has_elevation = any(value is not None for row in elevations for value in row)
        result = {
            "city": {"id": city.id, "name": city.name},
            "center": {"latitude": float(city.latitude), "longitude": float(city.longitude)},
            "bounds": bounds,
            "features": features,
            "counts": counts,
            "building_height_sources": height_counts,
            "terrain": {
                "source": "NASA SRTM 90m via OpenTopoData",
                "grid_size": TERRAIN_GRID_SIZE,
                "elevations_m": elevations,
                "available": has_elevation,
            },
            "sources": {
                "osm": {
                    "name": "OpenStreetMap contributors",
                    "license": "ODbL 1.0",
                    "attribution": "© OpenStreetMap contributors",
                    "method": osm_method,
                    "available": osm_available,
                    "cached": osm_method == "local OSM extract",
                    "partial": osm_partial,
                    "error": osm_error,
                },
                "terrain": {
                    "name": "NASA SRTM 90m via OpenTopoData",
                    "available": has_elevation,
                    "cached": False,
                    "error": elevation_error,
                },
            },
            "limitations": [
                "The Pune prototype covers the Kasba Peth–Shaniwar Wada heritage core (about 2.1 km east-west by 1.9 km north-south), not the municipal area.",
                "The selected bounds are a visualization prototype extent around central Pune, not a surveyed or administrative boundary.",
                "Building footprints and heights are only as complete as OpenStreetMap tagging; untagged building heights are illustrative, not measured.",
                "Procedurally placed tree models are illustrative; only mapped natural=tree points are geographic tree records.",
                "Terrain uses a sampled SRTM elevation grid and is visibly generalized at this viewport scale.",
                "If elevation data is unavailable, the map surface stays flat and neutral; it does not represent measured terrain.",
                "ClimateVerse currently has no intervention coordinates, ward indicators, or validated local impact surfaces; policy results remain city-wide model outputs.",
            ],
        }
        if osm_available and counts["boundary"] == 0:
            result["limitations"].append(
                "No matching Pune administrative boundary relation was returned by OpenStreetMap; no boundary was inferred."
            )
        if osm_method == "local OSM extract":
            result["limitations"].append(
                "OSM features came from a locally bundled extract; refresh the extract to reflect subsequent OSM edits."
            )

        if osm_available or has_elevation:
            _write_cache(cache_path, result)
            _cache[city_key] = (time.monotonic() + CACHE_SECONDS, result)
        return result


def _read_cache(
    cache_path: Path,
    city_id: str,
    city_name: str,
    bounds: Dict[str, float],
) -> Optional[Dict[str, Any]]:
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if payload.get("bounds") != bounds or not isinstance(payload.get("data"), dict):
        return None
    data = payload["data"]
    if not isinstance(data.get("features"), list) or not isinstance(data.get("sources"), dict):
        return None
    data["city"] = {"id": city_id, "name": city_name}
    return payload


def _write_cache(cache_path: Path, data: Dict[str, Any]) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "cached_at": datetime.now(timezone.utc).isoformat(),
            "bounds": data["bounds"],
            "data": data,
        }
        temporary_path = cache_path.with_suffix(".tmp")
        temporary_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        temporary_path.replace(cache_path)
    except OSError as exc:
        logger.warning("Could not write geographic cache %s: %s", cache_path, exc)
