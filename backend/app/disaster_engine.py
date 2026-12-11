"""Disaster simulation: flood, heatwave, wildfire, drought (demo models)."""
from typing import Dict, Any


def simulate_disaster(disaster_type: str, year: int, severity: float,
                       population: int = 7_400_000, buildings_total: int = 5000) -> Dict[str, Any]:
    severity = max(0.05, min(1.0, severity))

    profiles = {
        "flood": {
            "affected_population_pct": 0.03 + 0.15 * severity,
            "affected_buildings_pct": 0.04 + 0.18 * severity,
            "economic_loss_per_severity": 180,
            "timeline": [
                "Heavy rainfall begins across catchment areas",
                "River and lake water levels rise above safe thresholds",
                "Low-lying roads and underpasses begin flooding",
                "Buildings in flood-prone districts report water ingress",
                "Emergency response and evacuation of affected zones",
            ],
        },
        "heatwave": {
            "affected_population_pct": 0.10 + 0.35 * severity,
            "affected_buildings_pct": 0.01 * severity,
            "economic_loss_per_severity": 90,
            "timeline": [
                "Temperatures rise 5-8°C above seasonal average",
                "Peak electricity demand surges for cooling",
                "Heat-health advisories issued for vulnerable groups",
                "Water demand spikes, stressing reservoirs",
                "Productivity losses in outdoor labor sectors",
            ],
        },
        "wildfire": {
            "affected_population_pct": 0.01 + 0.06 * severity,
            "affected_buildings_pct": 0.005 + 0.03 * severity,
            "economic_loss_per_severity": 140,
            "timeline": [
                "Dry vegetation and high temperatures raise fire risk",
                "Ignition detected in forest/green-cover zone",
                "Fire spreads driven by wind conditions",
                "Nearby structures and green cover threatened",
                "Firefighting and containment operations underway",
            ],
        },
        "drought": {
            "affected_population_pct": 0.08 + 0.30 * severity,
            "affected_buildings_pct": 0.0,
            "economic_loss_per_severity": 160,
            "timeline": [
                "Rainfall deficit accumulates over multiple months",
                "Reservoir and groundwater levels decline steadily",
                "Water rationing introduced in affected districts",
                "Agricultural and industrial water users curtailed",
                "Economic losses mount in water-intensive sectors",
            ],
        },
    }
    profile = profiles.get(disaster_type, profiles["flood"])

    affected_population = int(population * profile["affected_population_pct"])
    affected_buildings = int(buildings_total * profile["affected_buildings_pct"])
    economic_loss_crore = round(profile["economic_loss_per_severity"] * severity * 10, 1)

    recommendations = {
        "flood": "Invest in stormwater drainage upgrades, restore natural floodplains, and enforce "
                 "building codes in low-lying districts. Rainwater harvesting reduces runoff pressure.",
        "heatwave": "Expand urban tree canopy and reflective roofing, open public cooling centers, and "
                    "shift peak-demand industrial operations to off-peak hours.",
        "wildfire": "Create defensible buffer zones around forest-adjacent development and maintain "
                    "fire breaks; expand early-warning sensor networks.",
        "drought": "Accelerate rainwater harvesting and smart irrigation adoption, diversify water "
                   "sources, and implement tiered water pricing to curb non-essential use.",
    }

    return {
        "disaster_type": disaster_type,
        "year": year,
        "severity": severity,
        "affected_population": affected_population,
        "affected_buildings": affected_buildings,
        "economic_loss_crore": economic_loss_crore,
        "timeline": profile["timeline"],
        "ai_recommendation": recommendations.get(disaster_type, recommendations["flood"]),
        "preventive_interventions": PREVENTIVE_INTERVENTIONS.get(disaster_type, []),
    }


# Which interventions from the policy catalog most directly reduce each
# disaster's risk — used both to explain *why* a predicted risk exists and to
# point the user toward the specific levers that would prevent it.
PREVENTIVE_INTERVENTIONS = {
    "flood": ["rainwater_harvesting", "green_buildings", "smart_irrigation"],
    "heatwave": ["tree_plantation", "green_buildings", "smart_grid"],
    "wildfire": ["tree_plantation", "industrial_upgrades"],
    "drought": ["rainwater_harvesting", "smart_irrigation", "tree_plantation"],
}


def predict_disaster_risks(latest_year: Dict[str, Any], baseline: Dict[str, Any]) -> list:
    """
    Predicts which disasters are most likely if the current trajectory
    continues *without further intervention* — this is the "predict first"
    step requested before recommending policies. Uses the same simulated
    indicators already computed by the simulation engine (water availability,
    green cover, temperature) rather than inventing a separate model, so the
    prediction is consistent with whatever scenario/policy is active.

    Returns a list of {disaster_type, risk_score (0-100), risk_level, reasoning,
    preventive_interventions}, sorted by risk_score descending.
    """
    water = latest_year.get("water_availability_pct", 60)
    green = latest_year.get("green_cover_pct", 20)
    temp = latest_year.get("temperature_c", 27)
    renewable = latest_year.get("renewable_pct", 15)
    baseline_temp = baseline.get("temperature_c", 26.8)
    baseline_water = baseline.get("water_availability_pct", 68)

    risks = []

    drought_score = max(0, min(100, (baseline_water - water) * 1.4 + max(0, 30 - green) * 0.6))
    risks.append({
        "disaster_type": "drought",
        "risk_score": round(drought_score, 1),
        "reasoning": f"Projected water availability is {water}% (baseline {baseline_water}%). "
                     f"{'A sustained decline' if water < baseline_water else 'A modest buffer remains'}, "
                     f"and green cover of {green}% offers {'limited' if green < 25 else 'reasonable'} "
                     f"natural water retention.",
    })

    heatwave_score = max(0, min(100, (temp - baseline_temp) * 18 + max(0, 25 - green) * 0.8))
    risks.append({
        "disaster_type": "heatwave",
        "risk_score": round(heatwave_score, 1),
        "reasoning": f"Projected temperature is {temp}°C, {'up' if temp > baseline_temp else 'down'} "
                     f"{abs(round(temp - baseline_temp, 1))}°C from the {baseline_temp}°C baseline. Low "
                     f"green cover ({green}%) reduces natural cooling, compounding urban heat-island effects.",
    })

    flood_score = max(0, min(100, max(0, 35 - green) * 1.2 + (water - baseline_water > 15) * 20))
    risks.append({
        "disaster_type": "flood",
        "risk_score": round(flood_score, 1),
        "reasoning": f"Green cover of {green}% means {'less' if green < 30 else 'more'} permeable surface "
                     f"to absorb heavy rainfall; without drainage/rainwater-harvesting capacity, runoff "
                     f"risk in low-lying districts stays elevated.",
    })

    wildfire_score = max(0, min(100, (temp - baseline_temp) * 10 + max(0, 20 - green) * 0.5))
    risks.append({
        "disaster_type": "wildfire",
        "risk_score": round(wildfire_score, 1),
        "reasoning": f"Rising temperatures ({temp}°C) and green-cover stress increase dry-vegetation risk "
                     f"near forest-adjacent development, though Pune's overall wildfire exposure is "
                     f"moderate compared to drought/heat risk.",
    })

    for r in risks:
        r["risk_level"] = "High" if r["risk_score"] >= 60 else "Moderate" if r["risk_score"] >= 30 else "Low"
        r["preventive_interventions"] = PREVENTIVE_INTERVENTIONS.get(r["disaster_type"], [])

    risks.sort(key=lambda r: r["risk_score"], reverse=True)
    return risks
