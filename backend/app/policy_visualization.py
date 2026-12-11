"""Data-driven visual metadata for policy simulations.

The simulation engines remain the source of every displayed result. This module
maps registered indicators and legacy policy domains to city-wide impact overlays.
"""
from typing import Any, Dict, Iterable, List, Optional, Set

from app.climate_knowledge import INDICATOR_REGISTRY, INTERVENTION_REGISTRY
from app.policy_engine import INTERVENTION_PROFILES


VISUAL_DOMAIN_CONFIG: Dict[str, Dict[str, str]] = {
    "renewable_energy": {"label": "Energy", "color": "#f3b64c", "element": "sun"},
    "sustainable_transport": {"label": "Transport", "color": "#4b9ee8", "element": "route"},
    "forestry": {"label": "Forests", "color": "#47b978", "element": "canopy"},
    "urban_heat": {"label": "Urban heat", "color": "#ed7658", "element": "heat"},
    "water_security": {"label": "Water", "color": "#48b8d2", "element": "water"},
    "waste_management": {"label": "Waste", "color": "#ab8bd5", "element": "cycle"},
    "biodiversity": {"label": "Biodiversity", "color": "#7bbd64", "element": "leaf"},
    "disaster_risk": {"label": "Resilience", "color": "#e38d57", "element": "shield"},
    "carbon_emissions": {"label": "Emissions", "color": "#82919d", "element": "cloud"},
    "air_quality": {"label": "Air quality", "color": "#94b5b5", "element": "air"},
    "climate_resilience": {"label": "Livelihoods and economy", "color": "#d5a25f", "element": "people"},
    "green_cover": {"label": "Green cover", "color": "#47b978", "element": "canopy"},
    "energy": {"label": "Energy", "color": "#f3b64c", "element": "sun"},
    "transport": {"label": "Transport", "color": "#4b9ee8", "element": "route"},
    "water": {"label": "Water", "color": "#48b8d2", "element": "water"},
    "plastic_waste": {"label": "Waste", "color": "#ab8bd5", "element": "cycle"},
    "solid_waste": {"label": "Waste", "color": "#ab8bd5", "element": "cycle"},
    "industrial_water": {"label": "Water", "color": "#48b8d2", "element": "water"},
    "construction": {"label": "Buildings and energy", "color": "#d5a25f", "element": "building"},
    "industry": {"label": "Industry and emissions", "color": "#82919d", "element": "cloud"},
    "fiscal_policy": {"label": "Economy and emissions", "color": "#d5a25f", "element": "people"},
    "generic": {"label": "City systems", "color": "#8c9a9d", "element": "city"},
}

# The legacy engine exposes city-level metrics rather than the newer indicator
# registry. These are metadata mappings only; values still come from that engine.
LEGACY_DOMAIN_INDICATORS: Dict[str, List[str]] = {
    "green_cover": ["green_cover_pct", "biodiversity_index", "co2_mt"],
    "energy": ["renewable_pct", "co2_mt", "aqi"],
    "transport": ["co2_mt", "aqi", "ev_adoption_pct"],
    "fiscal_policy": ["co2_mt", "aqi", "gdp_billion_usd", "employment_index"],
    "plastic_waste": ["aqi"],
    "water": ["water_availability_pct"],
    "construction": ["green_cover_pct", "temperature_c", "gdp_billion_usd"],
    "industry": ["co2_mt", "aqi", "gdp_billion_usd", "employment_index"],
    "industrial_water": ["water_availability_pct"],
    "solid_waste": ["aqi"],
}

LEGACY_INDICATOR_META: Dict[str, Dict[str, str]] = {
    "green_cover_pct": {"name": "Green Cover", "unit": "%", "domain": "forestry", "direction": "higher_is_better"},
    "ev_adoption_pct": {"name": "EV Adoption", "unit": "%", "domain": "sustainable_transport", "direction": "higher_is_better"},
}

# Visual mappings describe the meaning of an indicator, not a project location.
# All current simulation outputs are city aggregates, so these remain non-spatial.
INDICATOR_VISUAL_EFFECTS: Dict[str, Dict[str, str]] = {
    "renewable_pct": {"type": "rooftop_features", "label": "Rooftop energy transition", "color": "#f3b64c"},
    "renewable_generation_gwh": {"type": "rooftop_features", "label": "Renewable generation", "color": "#f3b64c"},
    "forest_cover_pct": {"type": "vegetation_coverage", "label": "Forest coverage", "color": "#47b978"},
    "green_cover_pct": {"type": "vegetation_coverage", "label": "Green coverage", "color": "#47b978"},
    "carbon_sequestration": {"type": "vegetation_coverage", "label": "Carbon sequestration", "color": "#47b978"},
    "biodiversity_index": {"type": "vegetation_coverage", "label": "Biodiversity", "color": "#7bbd64"},
    "water_availability_pct": {"type": "water_infrastructure", "label": "Water availability", "color": "#48b8d2"},
    "groundwater_level": {"type": "water_infrastructure", "label": "Groundwater health", "color": "#48b8d2"},
    "waste_tonnes": {"type": "waste_infrastructure", "label": "Unmanaged waste", "color": "#ab8bd5"},
    "recycled_tonnes": {"type": "waste_infrastructure", "label": "Material recovery", "color": "#ab8bd5"},
    "segregated_households": {"type": "waste_infrastructure", "label": "Waste segregation", "color": "#ab8bd5"},
    "ev_adoption_pct": {"type": "transport_infrastructure", "label": "Electric vehicle adoption", "color": "#4b9ee8"},
    "co2_mt": {"type": "environmental_overlay", "label": "Greenhouse-gas emissions", "color": "#82919d"},
    "aqi": {"type": "environmental_overlay", "label": "Air quality", "color": "#94b5b5"},
    "pm25": {"type": "environmental_overlay", "label": "PM2.5 concentration", "color": "#94b5b5"},
    "temperature_c": {"type": "environmental_overlay", "label": "Temperature", "color": "#ed7658"},
    "transport_emissions": {"type": "transport_infrastructure", "label": "Transport emissions", "color": "#4b9ee8"},
    "forest_loss_ha": {"type": "environmental_overlay", "label": "Forest loss", "color": "#47b978"},
    "energy_demand": {"type": "environmental_overlay", "label": "Energy demand", "color": "#f3b64c"},
    "flood_risk": {"type": "environmental_overlay", "label": "Flood risk", "color": "#48b8d2"},
    "drought_risk": {"type": "environmental_overlay", "label": "Drought risk", "color": "#48b8d2"},
    "heat_risk": {"type": "environmental_overlay", "label": "Heat risk", "color": "#ed7658"},
    "employment_index": {"type": "city_indicator", "label": "Employment", "color": "#d5a25f"},
    "gdp_billion_usd": {"type": "city_indicator", "label": "Economic output", "color": "#d5a25f"},
}

# Physical scene objects are tied to the intervention that creates them,
# never to a co-benefit indicator shared by unrelated interventions.
INTERVENTION_VISUAL_TYPES: Dict[str, str] = {
    "solar_expansion": "rooftop_features",
    "urban_tree_planting": "vegetation_coverage",
    "reforestation": "vegetation_coverage",
    "habitat_restoration": "vegetation_coverage",
    "public_transport": "transport_infrastructure",
    "ev_adoption": "transport_infrastructure",
}
INTERVENTION_VISUAL_COLORS: Dict[str, str] = {
    "solar_expansion": "#2389bd",
    "urban_tree_planting": "#47b978",
    "reforestation": "#47b978",
    "habitat_restoration": "#7bbd64",
    "public_transport": "#4b9ee8",
    "ev_adoption": "#4b9ee8",
}


def _layer_config(domain: str) -> Dict[str, str]:
    return {**VISUAL_DOMAIN_CONFIG["generic"], **VISUAL_DOMAIN_CONFIG.get(domain, {})}


def build_policy_visualization(interventions: Iterable[Dict[str, Any]], *, legacy: bool = False) -> Dict[str, Any]:
    """Resolve every selected intervention into layers from registered impacts/domains."""
    intervention_views: List[Dict[str, Any]] = []
    layer_indicators: Dict[str, Set[str]] = {}

    for allocation in interventions:
        intervention_id = str(allocation.get("intervention_id") or "")
        definition = INTERVENTION_REGISTRY.get(intervention_id)
        legacy_definition = INTERVENTION_PROFILES.get(intervention_id)
        if legacy:
            domain = str((legacy_definition or {}).get("domain") or "generic")
            indicator_ids = LEGACY_DOMAIN_INDICATORS.get(domain, [])
            name = intervention_id.replace("_", " ").title()
            description = "Legacy policy effect, interpreted by the existing city simulation."
            supported = bool(legacy_definition)
        elif definition:
            domain = definition["domain"]
            indicator_ids = [impact["indicator"] for impact in definition["impacts"]]
            name = definition["name"]
            description = definition["description"]
            supported = True
        else:
            domain = "generic"
            indicator_ids = []
            name = intervention_id.replace("_", " ").title() or "Unregistered intervention"
            description = "No simulation profile or 3D representation is registered for this intervention yet."
            supported = False

        indicators = [indicator_id for indicator_id in dict.fromkeys(indicator_ids)
                      if indicator_id in INDICATOR_REGISTRY or indicator_id in LEGACY_INDICATOR_META]
        visual = _layer_config(domain)
        visual_key = domain if domain in VISUAL_DOMAIN_CONFIG else "generic"
        visual_effects = [
            {
                "indicator_id": indicator_id,
                "type": INTERVENTION_VISUAL_TYPES.get(intervention_id, effect["type"]),
                "label": effect["label"],
                "color": effect["color"],
                "geographic_level": "city",
                "spatial_data_available": False,
                "visual_parameters": {
                    "color": effect["color"],
                    "render_mode": "citywide_indicator",
                },
            }
            for indicator_id in indicators
            if (effect := INDICATOR_VISUAL_EFFECTS.get(indicator_id)) is not None
        ]
        if not legacy and intervention_id in INTERVENTION_VISUAL_TYPES and definition:
            primary = next((item for item in definition["impacts"] if item["is_primary"]), None)
            if primary:
                effect = INDICATOR_VISUAL_EFFECTS.get(primary["indicator"], {})
                visual_effects = [{
                    "indicator_id": primary["indicator"],
                    "type": INTERVENTION_VISUAL_TYPES[intervention_id],
                    "label": effect.get("label", name),
                    "color": INTERVENTION_VISUAL_COLORS.get(
                        intervention_id, effect.get("color", visual["color"])
                    ),
                    "geographic_level": "city",
                    "spatial_data_available": False,
                    "visual_parameters": {
                        "color": INTERVENTION_VISUAL_COLORS.get(
                            intervention_id, effect.get("color", visual["color"])
                        ),
                        "render_mode": "illustrative_intervention_count",
                    },
                }]
        if indicators:
            layer_indicators.setdefault(visual_key, set()).update(indicators)
        visualization_status = "supported" if supported and visual_effects else "unsupported"
        if not supported:
            visualization_note = "The intervention is not registered; no visual effect is inferred."
        elif not visual_effects:
            visualization_note = "No supported visual mapping exists for this intervention's indicators."
        else:
            visualization_note = "City-wide modeled indicators only; no project locations or ward geometry are available."
        intervention_views.append({
            "id": intervention_id,
            "name": name,
            "domain": domain,
            "quantity": allocation.get("quantity"),
            "unit": allocation.get("unit") or ("intensity (0–100)" if legacy else ""),
            "description": description,
            "supported": supported,
            "indicator_ids": indicators,
            "visual": {"element": visual["element"], "label": visual["label"], "color": visual["color"]},
            "visualization_status": visualization_status,
            "visualization_note": visualization_note,
            "visual_effects": visual_effects,
        })

    layers = []
    for domain, indicator_ids in layer_indicators.items():
        visual = _layer_config(domain)
        layers.append({
            "id": domain,
            "domain": domain,
            "label": visual["label"],
            "element": visual["element"],
            "color": visual["color"],
            "indicator_ids": sorted(indicator_ids),
            "spatial_data_available": False,
            "geographic_level": "city",
            "representation": "citywide_modeled_impact",
        })

    return {
        "mode": "citywide_modeled_overlay",
        "spatial_data_available": False,
        "geographic_level": "city",
        "note": "No intervention coordinates or ward-level results are available. Policy indicators are city-wide aggregates; no facility locations are inferred or drawn. Numeric outcomes come from the selected policy simulation.",
        "interventions": intervention_views,
        "layers": layers,
    }


def indicator_metadata(indicator_id: str) -> Optional[Dict[str, str]]:
    definition = INDICATOR_REGISTRY.get(indicator_id) or LEGACY_INDICATOR_META.get(indicator_id)
    if not definition:
        return None
    visual = _layer_config(definition.get("domain", "generic"))
    return {
        "id": indicator_id,
        "name": definition["name"],
        "unit": definition["unit"],
        "domain": definition["domain"],
        "direction": definition["direction"],
        "color": visual["color"],
    }
