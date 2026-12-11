"""
Procedural city layout generator.
===================================
Produces a dense, orthogonal grid-block city (closer to a real aerial city
render than a handful of radial clusters): a tighter, taller downtown core,
a mid-density residential/commercial ring, a sparser industrial/suburban
edge, a full street grid instead of a few spokes, and reserved zones for a
river, forest patches, a running track, and a stadium — all DEMO DATA,
deterministically generated from a fixed seed so every environment produces
the identical city.

Coordinates are in "world units" (the same space Building.x/z etc. already
use); the frontend divides by 10 to get Three.js scene units.
"""
import math
import random
from typing import Dict, Any, List

# --- Reserved landmark zones, shared by seed.py (forests/water) and the
# digital-twin API (stadium + track), so buildings never overlap them. ---
RIVER_PATH = [[-400 + i * 40, 15 * math.sin(i / 2)] for i in range(21)]
FOREST_ZONES = [
    {"name": "Aarey-style Green Belt North", "x": 250, "z": -150, "radius": 70},
    {"name": "Katraj Hills Forest", "x": -280, "z": 180, "radius": 85},
    {"name": "Riverside Green Corridor", "x": 0, "z": 320, "radius": 60},
    {"name": "Urban Forest Patch East", "x": 320, "z": 60, "radius": 55},
]
WATER_ZONES = [
    {"name": "Khadakwasla Reservoir (Demo)", "x": -200, "z": 250, "radius": 45},
    {"name": "Pashan Lake (Demo)", "x": 180, "z": -220, "radius": 35},
]
STADIUM_ZONE = {"name": "Shivaji Municipal Stadium (Demo)", "x": 260, "z": 260, "radius": 42}
TRACK_ZONE = {"name": "Balewadi Athletics Track (Demo)", "x": -120, "z": -260, "radius_x": 55, "radius_z": 34}

GRID_SPACING = 13
GRID_HALF_EXTENT = 355


def _in_circle(x: float, z: float, cx: float, cz: float, r: float, pad: float = 12) -> bool:
    return (x - cx) ** 2 + (z - cz) ** 2 <= (r + pad) ** 2


def _in_ellipse(x: float, z: float, cx: float, cz: float, rx: float, rz: float, pad: float = 10) -> bool:
    return ((x - cx) / (rx + pad)) ** 2 + ((z - cz) / (rz + pad)) ** 2 <= 1


def _near_river(x: float, z: float, pad: float = 16) -> bool:
    # river runs roughly along z = 15*sin(x_index/2) for x in [-400,400]; approximate
    # with a coarse band check against sampled points for a cheap, good-enough test.
    for px, pz in RIVER_PATH:
        if abs(x - px) < 22 and abs(z - pz) < pad:
            return True
    return False


def _reserved(x: float, z: float) -> bool:
    if _near_river(x, z):
        return True
    for f in FOREST_ZONES:
        if _in_circle(x, z, f["x"], f["z"], f["radius"]):
            return True
    for w in WATER_ZONES:
        if _in_circle(x, z, w["x"], w["z"], w["radius"]):
            return True
    if _in_circle(x, z, STADIUM_ZONE["x"], STADIUM_ZONE["z"], STADIUM_ZONE["radius"]):
        return True
    if _in_ellipse(x, z, TRACK_ZONE["x"], TRACK_ZONE["z"], TRACK_ZONE["radius_x"], TRACK_ZONE["radius_z"]):
        return True
    return False


def _zone_profile(dist_from_center: float) -> Dict[str, Any]:
    """Density/height/footprint/type profile as a function of distance from
    the city center — dense, tall, small-footprint downtown fading out to a
    sparse, low, large-footprint suburban edge, matching how real cities
    (and the reference aerial render) actually read from above."""
    if dist_from_center < 70:
        return {"density": 0.96, "height": (22, 85), "footprint": (6, 12),
                "types": ["commercial", "mixed", "institutional"], "extra_prob": 0.45}
    if dist_from_center < 150:
        return {"density": 0.85, "height": (12, 45), "footprint": (7, 14),
                "types": ["mixed", "residential", "commercial"], "extra_prob": 0.22}
    if dist_from_center < 240:
        return {"density": 0.68, "height": (6, 22), "footprint": (8, 18),
                "types": ["residential", "mixed", "industrial"], "extra_prob": 0.1}
    if dist_from_center < 330:
        return {"density": 0.44, "height": (5, 14), "footprint": (10, 22),
                "types": ["residential", "industrial"], "extra_prob": 0.02}
    return {"density": 0.22, "height": (4, 10), "footprint": (10, 24),
            "types": ["residential"], "extra_prob": 0.0}


def generate_city_layout(seed_value: int = 42) -> Dict[str, Any]:
    rng = random.Random(seed_value)
    buildings: List[Dict[str, Any]] = []

    steps = list(range(-GRID_HALF_EXTENT, GRID_HALF_EXTENT + 1, GRID_SPACING))
    for gx in steps:
        for gz in steps:
            dist = math.hypot(gx, gz)
            if dist > GRID_HALF_EXTENT:
                continue
            # small per-cell jitter so it doesn't look like a perfect checkerboard
            x = gx + rng.uniform(-3.5, 3.5)
            z = gz + rng.uniform(-3.5, 3.5)
            if _reserved(x, z):
                continue

            profile = _zone_profile(dist)
            if rng.random() > profile["density"]:
                continue

            btype = rng.choice(profile["types"])
            h_lo, h_hi = profile["height"]
            f_lo, f_hi = profile["footprint"]
            height = rng.uniform(h_lo, h_hi)
            # occasional landmark tower breaking the skyline, like the scattered
            # taller blocks visible in the reference render
            if rng.random() < 0.04 and dist < 200:
                height *= rng.uniform(1.4, 2.2)

            buildings.append({
                "x": round(x, 1), "z": round(z, 1), "height": round(height, 1),
                "w": round(rng.uniform(f_lo, f_hi), 1), "d": round(rng.uniform(f_lo, f_hi), 1),
                "type": btype, "district_type": btype if btype != "mixed" else "mixed",
            })

            # denser cores get a second, smaller infill building per cell —
            # this is what gives the reference image its packed downtown feel
            if rng.random() < profile["extra_prob"]:
                ox, oz = rng.uniform(-5, 5), rng.uniform(-5, 5)
                ix, iz = x + ox, z + oz
                if not _reserved(ix, iz):
                    buildings.append({
                        "x": round(ix, 1), "z": round(iz, 1),
                        "height": round(height * rng.uniform(0.4, 0.8), 1),
                        "w": round(rng.uniform(f_lo * 0.6, f_hi * 0.8), 1),
                        "d": round(rng.uniform(f_lo * 0.6, f_hi * 0.8), 1),
                        "type": btype, "district_type": btype if btype != "mixed" else "mixed",
                    })

    # --- Road grid: a real orthogonal street network across the buildable
    # area (not just a few radial spokes), plus arterial diagonals, a
    # highway ring, and the metro line. ---
    roads: List[Dict[str, Any]] = []
    grid_lines_x = list(range(-GRID_HALF_EXTENT, GRID_HALF_EXTENT + 1, GRID_SPACING * 2))
    for i, gx in enumerate(grid_lines_x):
        roads.append({
            "name": f"Street {i+1}N-S", "type": "local",
            "path": [[gx, -GRID_HALF_EXTENT], [gx, GRID_HALF_EXTENT]],
            "traffic_level": round(rng.uniform(0.2, 0.6), 2),
        })
    for i, gz in enumerate(grid_lines_x):
        roads.append({
            "name": f"Street {i+1}E-W", "type": "local",
            "path": [[-GRID_HALF_EXTENT, gz], [GRID_HALF_EXTENT, gz]],
            "traffic_level": round(rng.uniform(0.2, 0.6), 2),
        })

    # two arterial diagonals crossing downtown
    roads.append({"name": "Jangli Maharaj Arterial", "type": "arterial",
                   "path": [[-350, -350], [350, 350]], "traffic_level": 0.75})
    roads.append({"name": "Karve Arterial", "type": "arterial",
                   "path": [[-350, 350], [350, -350]], "traffic_level": 0.7})

    ring_path = [[230 * math.cos(a), 230 * math.sin(a)] for a in
                 [i / 32 * 2 * math.pi for i in range(33)]]
    roads.append({"name": "Outer Ring Road", "type": "highway", "path": ring_path, "traffic_level": 0.7})

    metro_path = [[-350, 0], [-150, 20], [0, 0], [150, -20], [350, 0]]
    roads.append({"name": "Pune Metro Line 1 (Demo)", "type": "metro", "path": metro_path, "traffic_level": 0.2})

    return {"buildings": buildings, "roads": roads}
