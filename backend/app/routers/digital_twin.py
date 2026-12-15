from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models
from app.city_layout import STADIUM_ZONE, TRACK_ZONE
from app.database import get_db
from app.geography import get_city_geography
from app.policy_visualization import build_policy_visualization, indicator_metadata

router = APIRouter(prefix="/api/digital-twin", tags=["digital-twin"])


@router.get("/{city_id}/geography")
async def get_geography(city_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Load real OSM geometry and SRTM terrain without using synthetic model geometry."""
    city = db.query(models.City).filter(models.City.id == city_id).first()
    if not city:
        raise HTTPException(status_code=404, detail="City not found")
    return await get_city_geography(city)


@router.get("/{city_id}")
def get_digital_twin(city_id: str, year: int = 2026, policy_id: Optional[str] = None,
                    scenario_id: Optional[str] = None, db: Session = Depends(get_db)):
    """Return the city's existing illustrative geometry without inventing policy effects."""
    city = db.query(models.City).filter(models.City.id == city_id).first()
    if not city:
        raise HTTPException(status_code=404, detail="City not found")

    buildings = db.query(models.Building).filter(models.Building.city_id == city_id).all()
    roads = db.query(models.Road).filter(models.Road.city_id == city_id).all()
    forests = db.query(models.Forest).filter(models.Forest.city_id == city_id).all()
    water_bodies = db.query(models.WaterBody).filter(models.WaterBody.city_id == city_id).all()
    industries = db.query(models.Industry).filter(models.Industry.city_id == city_id).all()
    energy = db.query(models.EnergySystem).filter(models.EnergySystem.city_id == city_id).all()
    transport = db.query(models.TransportSystem).filter(models.TransportSystem.city_id == city_id).all()

    policy = db.query(models.Policy).filter(models.Policy.id == policy_id).first() if policy_id else None
    scenario = None
    if policy:
        scenario = db.query(models.Scenario).filter(models.Scenario.id == policy.scenario_id).first()
    elif scenario_id:
        scenario = db.query(models.Scenario).filter(models.Scenario.id == scenario_id).first()
    start_year = scenario.start_year if scenario else 2026
    end_year = scenario.end_year if scenario else 2050
    progress = max(0.0, min(1.0, (year - start_year) / max(1, end_year - start_year)))

    return {
        "city": {"id": city.id, "name": city.name, "latitude": city.latitude,
                 "longitude": city.longitude, "population": city.population, "is_demo_data": True},
        "year": year,
        "progress": round(progress, 3),
        "policy_id": policy_id,
        "policy_name": policy.name if policy else None,
        "spatial_data_available": False,
        "buildings": [{"id": b.id, "type": b.building_type, "x": b.x, "z": b.z, "height": b.height,
                        "w": b.footprint_w, "d": b.footprint_d, "has_solar": bool(b.has_solar),
                        "co2_kg": b.co2_kg} for b in buildings],
        "roads": [{"id": r.id, "name": r.name, "type": r.road_type, "path": r.path,
                   "traffic_level": r.traffic_level} for r in roads],
        "forests": [{"id": f.id, "name": f.name, "x": f.center_x, "z": f.center_z, "radius": f.radius,
                     "tree_count": f.tree_count, "carbon_storage_tons": f.carbon_storage_tons,
                     "biodiversity_index": f.biodiversity_index} for f in forests],
        "water_bodies": [{"id": w.id, "name": w.name, "type": w.body_type, "path": w.path,
                          "water_quality_index": w.water_quality_index,
                          "water_level_pct": w.water_level_pct, "flood_risk": w.flood_risk}
                         for w in water_bodies],
        "industries": [{"id": ind.id, "name": ind.name, "x": ind.x, "z": ind.z,
                        "emissions_tons_co2": ind.emissions_tons_co2,
                        "employees": ind.employees} for ind in industries],
        "energy_systems": [{"id": e.id, "type": e.source_type, "capacity_mw": e.capacity_mw,
                            "x": e.x, "z": e.z} for e in energy],
        "transport_systems": [{"id": t.id, "mode": t.mode, "fleet_size": t.fleet_size,
                               "daily_ridership": t.daily_ridership} for t in transport],
        "landmarks": {
            "stadium": {"name": STADIUM_ZONE["name"], "x": STADIUM_ZONE["x"], "z": STADIUM_ZONE["z"],
                        "radius": STADIUM_ZONE["radius"]},
            "running_track": {"name": TRACK_ZONE["name"], "x": TRACK_ZONE["x"], "z": TRACK_ZONE["z"],
                              "radius_x": TRACK_ZONE["radius_x"], "radius_z": TRACK_ZONE["radius_z"]},
        },
    }


def _state_value(state: Dict[str, Any], key: str) -> Any:
    value = state.get(key)
    return value if isinstance(value, (int, float)) else None


def build_policy_impact_timeline(
    policy: models.Policy,
    scenario: models.Scenario,
    allocations: List[Dict[str, Any]],
    *,
    horizon_year: int = 2050,
) -> Dict[str, Any]:
    """Run the selected policy and a no-policy baseline through existing engines."""
    from app.climate_knowledge import INDICATOR_REGISTRY

    # The Digital Twin timeline represents the current year onward. Keep
    # future-start scenarios intact, but do not show historical 2025 as its
    # first selectable year.
    start_year = max(2026, int(scenario.start_year or 2025))
    end_year = max(start_year + 1, horizon_year, int(scenario.end_year or horizon_year))
    num_years = end_year - start_year
    legacy = policy.source != "v2"

    if legacy:
        from app.policy_engine import translate_to_simulation_keys
        from app.simulation import run_full_simulation

        raw_interventions = policy.interventions or {}
        numeric_interventions = {
            key: float(value) for key, value in raw_interventions.items()
            if isinstance(value, (int, float))
        }
        simulator_interventions = translate_to_simulation_keys(numeric_interventions)
        projected_states = run_full_simulation(start_year, end_year, simulator_interventions)
        baseline_states = run_full_simulation(start_year, end_year, {})
        allocations_for_visuals = [
            {"intervention_id": key, "quantity": value, "unit": "intensity (0–100)"}
            for key, value in numeric_interventions.items() if value != 0
        ]
    else:
        from app.simulation_v2 import run_simulation

        baseline_overrides = None
        requirement = scenario.structured_requirement or {}
        goal = requirement.get("goal") or {}
        if goal.get("baseline_source") == "user_provided" and goal.get("indicator") and goal.get("baseline_value") is not None:
            baseline_overrides = {goal["indicator"]: float(goal["baseline_value"])}
        deadline = scenario.deadline or scenario.end_year
        projected_states = run_simulation(
            allocations, start_year=start_year, num_years=num_years,
            deadline=deadline, baseline_overrides=baseline_overrides,
        )
        baseline_states = run_simulation(
            [], start_year=start_year, num_years=num_years,
            deadline=deadline, baseline_overrides=baseline_overrides,
        )
        allocations_for_visuals = allocations

    visualization = build_policy_visualization(allocations_for_visuals, legacy=legacy)
    relevant_ids = list(dict.fromkeys(
        indicator_id
        for intervention in visualization["interventions"]
        for indicator_id in intervention["indicator_ids"]
    ))
    if not relevant_ids:
        # Unknown interventions can still expose metrics if an existing engine
        # produced them, without attributing a metric to an unsupported action.
        common_ids = set(projected_states[-1]) & set(baseline_states[-1])
        relevant_ids = [key for key in common_ids if key in INDICATOR_REGISTRY and
                        abs(float(projected_states[-1][key]) - float(baseline_states[-1][key])) > 1e-9]

    baseline_by_year = {int(row["year"]): row for row in baseline_states}
    projected_by_year = {int(row["year"]): row for row in projected_states}
    timeline = []
    if legacy:
        deployment_schedules: Dict[int, List[Dict[str, Any]]] = {}
    else:
        from app.simulation_v2.state import ramp_fraction

        buildout_deadline = scenario.deadline or scenario.end_year
        deadline_index = (int(buildout_deadline) - start_year) if buildout_deadline else num_years
        deadline_index = max(1, min(deadline_index, num_years))
        deployment_schedules = {}
        for year in sorted(set(baseline_by_year) & set(projected_by_year)):
            elapsed = max(0, year - start_year)
            current_fraction = ramp_fraction(elapsed, deadline_index)
            previous_fraction = ramp_fraction(max(0, elapsed - 1), deadline_index)
            deployment_schedules[year] = [
                {
                    "intervention_id": str(allocation.get("intervention_id") or ""),
                    "unit": str(allocation.get("unit") or ""),
                    "planned_quantity": float(allocation.get("quantity") or 0.0),
                    "cumulative_quantity": float(allocation.get("quantity") or 0.0) * current_fraction,
                    "annual_quantity": float(allocation.get("quantity") or 0.0) * (current_fraction - previous_fraction),
                }
                for allocation in allocations
                if allocation.get("intervention_id")
            ]
    for year in sorted(set(baseline_by_year) & set(projected_by_year)):
        baseline_state = baseline_by_year[year]
        projected_state = projected_by_year[year]
        values = {}
        for indicator_id in relevant_ids:
            metadata = indicator_metadata(indicator_id)
            baseline_value = _state_value(baseline_state, indicator_id)
            projected_value = _state_value(projected_state, indicator_id)
            if metadata is None or baseline_value is None or projected_value is None:
                continue
            delta = round(projected_value - baseline_value, 6)
            values[indicator_id] = {
                **metadata,
                "baseline": baseline_value,
                "projected": projected_value,
                "delta": delta,
                "changed": abs(delta) > 1e-9,
            }
        timeline.append({
            "year": year,
            "indicators": values,
            "implementation": deployment_schedules.get(year, []),
        })

    return {
        "available": bool(allocations_for_visuals),
        "policy_id": policy.id,
        "policy_name": policy.name,
        "policy_description": policy.description or "",
        "budget_crore": scenario.budget_crore,
        "policy_cost_crore": policy.cost_crore,
        "deadline": scenario.deadline or scenario.end_year or end_year,
        "source": "legacy_simulation" if legacy else "simulation_v2",
        "start_year": start_year,
        "end_year": end_year,
        "model_assumptions": True,
        "spatial_data_available": False,
        "note": visualization["note"],
        "visualization": visualization,
        "timeline": timeline,
        "unsupported_interventions": [
            entry["name"] for entry in visualization["interventions"]
            if entry["visualization_status"] == "unsupported"
        ],
        "limitations": [
            "Projected values come from ClimateVerse's simplified simulation model, not a validated forecast.",
            "No intervention-specific locations or ward-level results are available; city-wide indicators are not mapped to sites.",
        ],
    }


@router.get("/{city_id}/policy-impact")
def get_policy_impact(city_id: str, policy_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    city = db.query(models.City).filter(models.City.id == city_id).first()
    if not city:
        raise HTTPException(status_code=404, detail="City not found")
    policy = db.query(models.Policy).filter(models.Policy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    scenario = db.query(models.Scenario).filter(models.Scenario.id == policy.scenario_id).first()
    if not scenario or scenario.city_id != city_id:
        raise HTTPException(status_code=404, detail="Policy scenario not found")

    allocations: List[Dict[str, Any]] = []
    if policy.source == "v2":
        from app.persistence_v2 import get_policy_allocations

        allocations = get_policy_allocations(db, policy.id)
        if not allocations:
            allocations = (policy.candidate_snapshot or {}).get("allocations", [])
    return build_policy_impact_timeline(policy, scenario, allocations)
