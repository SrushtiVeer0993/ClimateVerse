"""
Intervention registry.

This is the single authoritative list of interventions ClimateVerse can
model — the reusable building blocks the Policy Engine combines into
candidate policies (see app/policy_engine.py, Phase 5).

Design rules (see the project brief this refactor implements):
- Real-world implementation units (MW installed, hectares protected,
  number of vehicles, ...), never an abstract 0-100 "intensity".
- Every impact coefficient is a documented, versioned MODEL ASSUMPTION
  (source_type="model_assumption") — a prototype magnitude used for
  decision-support simulation, not a scientifically validated figure.
  Cost figures are similarly model assumptions unless a real
  source_reference is configured later.
- One intervention can affect several indicators. `is_primary` marks
  the indicator the intervention is named/chosen for; the rest are
  co-benefits/side-effects the Impact Engine must also surface.
- This module holds DATA only. The formulas that turn a quantity + a
  coefficient into a simulated outcome live in app/simulation/*.

~20 interventions across the 12 climate domains, extendable to 30-40+
by adding more entries here (and re-running the seed).
"""
from typing import Any, Dict, List, Optional, TypedDict


class InterventionImpactDef(TypedDict):
    indicator: str
    effect_type: str  # "increases" | "decreases"
    coefficient: float  # effect per 1 unit of implementation quantity
    coefficient_unit: str
    is_primary: bool
    source_type: str
    description: str


class InterventionDef(TypedDict):
    id: str
    name: str
    domain: str
    description: str
    implementation_unit: str
    min_quantity: float
    max_quantity: float
    aliases: List[str]
    simulation_module: str
    cost_per_unit_crore: float
    cost_source_type: str
    impacts: List[InterventionImpactDef]


def _impact(
    indicator: str,
    effect_type: str,
    coefficient: float,
    coefficient_unit: str,
    is_primary: bool = False,
    description: str = "",
) -> InterventionImpactDef:
    return {
        "indicator": indicator,
        "effect_type": effect_type,
        "coefficient": coefficient,
        "coefficient_unit": coefficient_unit,
        "is_primary": is_primary,
        "source_type": "model_assumption",
        "description": description
        or "Prototype assumption used for decision-support simulation.",
    }


INTERVENTION_REGISTRY: Dict[str, InterventionDef] = {
    # ------------------------------------------------------------
    # RENEWABLE ENERGY
    # ------------------------------------------------------------
    "solar_expansion": {
        "id": "solar_expansion",
        "name": "Solar Expansion",
        "domain": "renewable_energy",
        "description": "Utility-scale and rooftop solar photovoltaic capacity addition.",
        "implementation_unit": "MW_installed",
        "min_quantity": 0,
        "max_quantity": 3000,
        "aliases": ["solar", "solar_power", "rooftop_solar", "solar_energy"],
        "simulation_module": "energy",
        "cost_per_unit_crore": 4.0,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("renewable_pct", "increases", 0.01, "%/MW", True),
            _impact("renewable_generation_gwh", "increases", 1.75, "GWh/year per MW; model assumption at 20% capacity factor", True),
            _impact("co2_mt", "decreases", 0.0015, "Mt/MW/year"),
            _impact("aqi", "decreases", 0.01, "AQI points/MW"),
        ],
    },
    "wind_energy": {
        "id": "wind_energy",
        "name": "Wind Energy",
        "domain": "renewable_energy",
        "description": "Onshore wind generation capacity addition.",
        "implementation_unit": "MW_installed",
        "min_quantity": 0,
        "max_quantity": 2000,
        "aliases": ["wind", "wind_power", "wind_farm"],
        "simulation_module": "energy",
        "cost_per_unit_crore": 6.0,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("renewable_pct", "increases", 0.012, "%/MW", True),
            _impact("renewable_generation_gwh", "increases", 2.63, "GWh/year per MW; model assumption at 30% capacity factor", True),
            _impact("co2_mt", "decreases", 0.0018, "Mt/MW/year"),
        ],
    },
    "battery_storage": {
        "id": "battery_storage",
        "name": "Battery Storage",
        "domain": "renewable_energy",
        "description": "Grid-scale battery storage enabling higher renewable penetration.",
        "implementation_unit": "MWh_capacity",
        "min_quantity": 0,
        "max_quantity": 5000,
        "aliases": ["battery", "storage", "grid_storage"],
        "simulation_module": "energy",
        "cost_per_unit_crore": 3.0,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("renewable_pct", "increases", 0.004, "%/MWh", True),
            _impact("energy_demand", "decreases", 0.001, "GWh/MWh (peak shaving)"),
        ],
    },
    # ------------------------------------------------------------
    # SUSTAINABLE TRANSPORT
    # ------------------------------------------------------------
    "ev_adoption": {
        "id": "ev_adoption",
        "name": "EV Adoption",
        "domain": "sustainable_transport",
        "description": "Electric vehicle adoption incentives/infrastructure.",
        "implementation_unit": "number_of_vehicles",
        "min_quantity": 0,
        "max_quantity": 500000,
        "aliases": ["ev", "electric_vehicles", "electric_vehicle"],
        "simulation_module": "transport",
        "cost_per_unit_crore": 0.012,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("transport_emissions", "decreases", 0.000004, "Mt/vehicle/year", True),
            _impact("co2_mt", "decreases", 0.000004, "Mt/vehicle/year"),
            _impact("aqi", "decreases", 0.00003, "AQI points/vehicle"),
        ],
    },
    "public_transport": {
        "id": "public_transport",
        "name": "Public Transport Expansion",
        "domain": "sustainable_transport",
        "description": "Bus fleet expansion (electric or CNG) for mass transit.",
        "implementation_unit": "buses_added",
        "min_quantity": 0,
        "max_quantity": 5000,
        "aliases": ["buses", "bus_fleet", "bus_expansion"],
        "simulation_module": "transport",
        "cost_per_unit_crore": 1.2,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("transport_emissions", "decreases", 0.0006, "Mt/bus/year", True),
            _impact("co2_mt", "decreases", 0.0006, "Mt/bus/year"),
            _impact("aqi", "decreases", 0.01, "AQI points/bus"),
        ],
    },
    "metro_expansion": {
        "id": "metro_expansion",
        "name": "Metro Expansion",
        "domain": "sustainable_transport",
        "description": "New metro/rail rapid-transit line length.",
        "implementation_unit": "km_added",
        "min_quantity": 0,
        "max_quantity": 150,
        "aliases": ["metro", "metro_rail", "rail_expansion"],
        "simulation_module": "transport",
        "cost_per_unit_crore": 350.0,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("transport_emissions", "decreases", 0.02, "Mt/km/year", True),
            _impact("co2_mt", "decreases", 0.02, "Mt/km/year"),
            _impact("aqi", "decreases", 0.3, "AQI points/km"),
        ],
    },
    # ------------------------------------------------------------
    # FORESTRY
    # ------------------------------------------------------------
    "forest_protection": {
        "id": "forest_protection",
        "name": "Forest Protection",
        "domain": "forestry",
        "description": "Legal/enforcement protection of existing forest from clearing.",
        "implementation_unit": "hectares_protected",
        "min_quantity": 0,
        "max_quantity": 50000,
        "aliases": ["protect_forest", "forest_conservation"],
        "simulation_module": "forestry",
        "cost_per_unit_crore": 0.05,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("forest_loss_ha", "decreases", 0.8, "ha loss avoided/ha protected/year", True),
            _impact("forest_cover_pct", "increases", 0.00002, "%/ha"),
            _impact("biodiversity_index", "increases", 0.0015, "index points/ha"),
            _impact("carbon_sequestration", "increases", 0.00003, "Mt/ha/year"),
            _impact("water_availability_pct", "increases", 0.0005, "%/ha (watershed protection)"),
        ],
    },
    "reforestation": {
        "id": "reforestation",
        "name": "Reforestation",
        "domain": "forestry",
        "description": "Active planting/restoration of forest on degraded or open land.",
        "implementation_unit": "hectares_restored",
        "min_quantity": 0,
        "max_quantity": 30000,
        "aliases": ["afforestation", "tree_plantation", "forest_restoration"],
        "simulation_module": "forestry",
        "cost_per_unit_crore": 0.08,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("forest_cover_pct", "increases", 0.00003, "%/ha", True),
            _impact("carbon_sequestration", "increases", 0.00004, "Mt/ha/year"),
            _impact("biodiversity_index", "increases", 0.002, "index points/ha"),
            _impact("water_availability_pct", "increases", 0.0006, "%/ha"),
        ],
    },
    "forest_fire_prevention": {
        "id": "forest_fire_prevention",
        "name": "Forest Fire Prevention",
        "domain": "forestry",
        "description": "Firebreaks, early-warning and rapid-response coverage for forest fires.",
        "implementation_unit": "hectares_covered",
        "min_quantity": 0,
        "max_quantity": 40000,
        "aliases": ["fire_prevention", "forest_fire_management"],
        "simulation_module": "forestry",
        "cost_per_unit_crore": 0.03,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("forest_loss_ha", "decreases", 0.3, "ha loss avoided/ha covered/year", True),
            _impact("carbon_sequestration", "increases", 0.00001, "Mt/ha/year"),
            _impact("biodiversity_index", "increases", 0.0008, "index points/ha"),
        ],
    },
    # ------------------------------------------------------------
    # WATER SECURITY
    # ------------------------------------------------------------
    "rainwater_harvesting": {
        "id": "rainwater_harvesting",
        "name": "Rainwater Harvesting",
        "domain": "water_security",
        "description": "Rainwater capture/storage capacity addition.",
        "implementation_unit": "million_litres_per_year",
        "min_quantity": 0,
        "max_quantity": 20000,
        "aliases": ["rainwater", "water_harvesting"],
        "simulation_module": "water",
        "cost_per_unit_crore": 0.15,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("water_availability_pct", "increases", 0.0008, "%/ML/year", True),
            _impact("groundwater_level", "increases", 0.0004, "index points/ML/year"),
            _impact("drought_risk", "decreases", 0.0003, "index points/ML/year"),
        ],
    },
    "wastewater_recycling": {
        "id": "wastewater_recycling",
        "name": "Wastewater Recycling",
        "domain": "water_security",
        "description": "Treated wastewater reuse capacity addition.",
        "implementation_unit": "million_litres_per_year",
        "min_quantity": 0,
        "max_quantity": 20000,
        "aliases": ["water_recycling", "wastewater_treatment"],
        "simulation_module": "water",
        "cost_per_unit_crore": 0.25,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("water_availability_pct", "increases", 0.0009, "%/ML/year", True),
            _impact("groundwater_level", "increases", 0.0002, "index points/ML/year"),
        ],
    },
    "smart_irrigation": {
        "id": "smart_irrigation",
        "name": "Smart Irrigation",
        "domain": "water_security",
        "description": "Efficient/metered irrigation coverage for agricultural land.",
        "implementation_unit": "hectares_covered",
        "min_quantity": 0,
        "max_quantity": 20000,
        "aliases": ["irrigation", "drip_irrigation"],
        "simulation_module": "water",
        "cost_per_unit_crore": 0.06,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("water_availability_pct", "increases", 0.0004, "%/ha", True),
            _impact("groundwater_level", "increases", 0.0003, "index points/ha"),
            _impact("drought_risk", "decreases", 0.0004, "index points/ha"),
        ],
    },
    # ------------------------------------------------------------
    # URBAN HEAT
    # ------------------------------------------------------------
    "urban_tree_planting": {
        "id": "urban_tree_planting",
        "name": "Urban Tree Planting",
        "domain": "urban_heat",
        "description": "Street/park tree planting for shade and cooling within the city.",
        "implementation_unit": "trees_planted",
        "min_quantity": 0,
        "max_quantity": 2000000,
        "aliases": ["urban_trees", "street_trees", "green_cover"],
        "simulation_module": "urban_heat",
        "cost_per_unit_crore": 0.00015,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("temperature_c", "decreases", 0.0000015, "°C/tree", True),
            _impact("heat_risk", "decreases", 0.000002, "index points/tree"),
            _impact("aqi", "decreases", 0.000004, "AQI points/tree"),
            _impact("biodiversity_index", "increases", 0.0000008, "index points/tree"),
        ],
    },
    "cool_roofs": {
        "id": "cool_roofs",
        "name": "Cool Roofs",
        "domain": "urban_heat",
        "description": "Reflective/high-albedo roof coating to reduce urban heat absorption.",
        "implementation_unit": "square_metres_covered",
        "min_quantity": 0,
        "max_quantity": 20000000,
        "aliases": ["reflective_roofs", "green_roofs"],
        "simulation_module": "urban_heat",
        "cost_per_unit_crore": 0.0006,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("temperature_c", "decreases", 0.00000012, "°C/m²", True),
            _impact("heat_risk", "decreases", 0.0000003, "index points/m²"),
            _impact("energy_demand", "decreases", 0.00002, "GWh/m² (cooling demand)"),
        ],
    },
    # ------------------------------------------------------------
    # WASTE MANAGEMENT
    # ------------------------------------------------------------
    "waste_segregation": {
        "id": "waste_segregation",
        "name": "Waste Segregation",
        "domain": "waste_management",
        "description": "Household-level source segregation program rollout.",
        "implementation_unit": "households_covered",
        "min_quantity": 0,
        "max_quantity": 1500000,
        "aliases": ["segregation", "source_segregation"],
        "simulation_module": "waste",
        "cost_per_unit_crore": 0.00008,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("waste_tonnes", "decreases", 0.05, "tonnes/year/household", True),
            _impact("segregated_households", "increases", 1.0, "households/household", False),
        ],
    },
    "recycling": {
        "id": "recycling",
        "name": "Recycling Capacity",
        "domain": "waste_management",
        "description": "Material recovery/recycling facility capacity addition.",
        "implementation_unit": "tonnes_per_year",
        "min_quantity": 0,
        "max_quantity": 500000,
        "aliases": ["recycling_capacity", "material_recovery"],
        "simulation_module": "waste",
        "cost_per_unit_crore": 0.004,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("waste_tonnes", "decreases", 1.0, "tonnes processed/tonne capacity/year", False),
            _impact("recycled_tonnes", "increases", 1.0, "tonnes recycled/tonne capacity/year", True),
            _impact("co2_mt", "decreases", 0.000002, "Mt/tonne capacity/year (avoided landfill methane)"),
        ],
    },
    # ------------------------------------------------------------
    # BIODIVERSITY
    # ------------------------------------------------------------
    "habitat_restoration": {
        "id": "habitat_restoration",
        "name": "Habitat Restoration",
        "domain": "biodiversity",
        "description": "Restoration of degraded natural habitat (wetlands, grasslands, scrub).",
        "implementation_unit": "hectares_restored",
        "min_quantity": 0,
        "max_quantity": 15000,
        "aliases": ["wetland_restoration", "ecosystem_restoration"],
        "simulation_module": "biodiversity",
        "cost_per_unit_crore": 0.1,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("biodiversity_index", "increases", 0.004, "index points/ha", True),
            _impact("forest_cover_pct", "increases", 0.00001, "%/ha"),
            _impact("carbon_sequestration", "increases", 0.00002, "Mt/ha/year"),
        ],
    },
    "protected_areas": {
        "id": "protected_areas",
        "name": "Protected Areas",
        "domain": "biodiversity",
        "description": "Legally designated protected/conservation area coverage.",
        "implementation_unit": "hectares_protected",
        "min_quantity": 0,
        "max_quantity": 30000,
        "aliases": ["conservation_area", "wildlife_sanctuary"],
        "simulation_module": "biodiversity",
        "cost_per_unit_crore": 0.02,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("biodiversity_index", "increases", 0.003, "index points/ha", True),
            _impact("forest_loss_ha", "decreases", 0.1, "ha/ha protected/year"),
        ],
    },
    # ------------------------------------------------------------
    # DISASTER RESILIENCE
    # ------------------------------------------------------------
    "flood_management": {
        "id": "flood_management",
        "name": "Flood Management Infrastructure",
        "domain": "disaster_risk",
        "description": "Drainage upgrades, embankments and flood-control infrastructure.",
        "implementation_unit": "km_infrastructure",
        "min_quantity": 0,
        "max_quantity": 500,
        "aliases": ["flood_control", "drainage_upgrade"],
        "simulation_module": "disasters",
        "cost_per_unit_crore": 8.0,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("flood_risk", "decreases", 0.08, "index points/km", True),
            _impact("water_availability_pct", "increases", 0.0002, "%/km (better retention)"),
        ],
    },
    "heat_action_plan": {
        "id": "heat_action_plan",
        "name": "Heat Action Plan",
        "domain": "disaster_risk",
        "description": "Cooling centers, early-warning systems and outreach for heat-risk population.",
        "implementation_unit": "population_covered",
        "min_quantity": 0,
        "max_quantity": 5000000,
        "aliases": ["heat_plan", "cooling_centers"],
        "simulation_module": "disasters",
        "cost_per_unit_crore": 0.00004,
        "cost_source_type": "model_assumption",
        "impacts": [
            _impact("heat_risk", "decreases", 0.000006, "index points/person covered", True),
        ],
    },
}


def _normalize_key(raw: str) -> str:
    return raw.strip().lower().replace(" ", "_").replace("-", "_")


def normalize_intervention_id(raw: Optional[str]) -> Optional[str]:
    """
    Resolve a free-text/AI-provided intervention name to a canonical
    intervention id in this registry, or None if unsupported.

    IMPORTANT: this NEVER silently substitutes a different, unrelated
    intervention — an unmatched name simply resolves to None so the
    caller can report it as unsupported (see docs/INTERVENTIONS.md).
    """
    if not raw:
        return None

    key = _normalize_key(str(raw))

    if key in INTERVENTION_REGISTRY:
        return key

    for intervention_id, definition in INTERVENTION_REGISTRY.items():
        if key in {_normalize_key(a) for a in definition["aliases"]}:
            return intervention_id

    return None


def interventions_for_domain(domain_id: str) -> List[str]:
    return [
        i_id
        for i_id, definition in INTERVENTION_REGISTRY.items()
        if definition["domain"] == domain_id
    ]


def interventions_for_indicator(indicator_id: str) -> List[str]:
    """
    All interventions that affect a given indicator, PRIMARY effects
    first — used so a cross-cutting indicator like co2_mt (whose
    canonical home domain, carbon_emissions, has no interventions of
    its own) can still be paired with the interventions that actually
    move it (solar, EV adoption, reforestation, ...), each of whose
    OWN home domain is elsewhere (renewable_energy, sustainable_
    transport, forestry).
    """
    primary: List[str] = []
    secondary: List[str] = []
    for i_id, definition in INTERVENTION_REGISTRY.items():
        for impact in definition["impacts"]:
            if impact["indicator"] == indicator_id:
                (primary if impact["is_primary"] else secondary).append(i_id)
                break
    return primary + secondary
