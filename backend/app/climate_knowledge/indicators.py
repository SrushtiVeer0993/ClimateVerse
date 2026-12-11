"""
Indicator registry.

An indicator is a single measurable quantity ClimateVerse can report on
and (where meaningful) accept as a user's target metric. Every
indicator has exactly one canonical "home" domain (used for validation
and grouping); domains may still reference indicators that live
elsewhere when discussing cross-cutting effects (e.g. the
disaster_risk domain cares about flood_risk even though its canonical
home is water_security).

direction:
    "lower_is_better"  -> a smaller value is the improvement (e.g. CO2, AQI)
    "higher_is_better"  -> a larger value is the improvement (e.g. forest cover)
"""
from typing import Dict, List, Optional, TypedDict


class IndicatorDef(TypedDict):
    id: str
    name: str
    unit: str
    description: str
    direction: str  # "lower_is_better" | "higher_is_better"
    domain: str


INDICATOR_REGISTRY: Dict[str, IndicatorDef] = {
    "co2_mt": {
        "id": "co2_mt",
        "name": "CO2 Emissions",
        "unit": "million tonnes CO2e/year",
        "description": "City-wide annual greenhouse-gas emissions.",
        "direction": "lower_is_better",
        "domain": "carbon_emissions",
    },
    "aqi": {
        "id": "aqi",
        "name": "Air Quality Index",
        "unit": "AQI",
        "description": "Composite ambient air-quality index.",
        "direction": "lower_is_better",
        "domain": "air_quality",
    },
    "pm25": {
        "id": "pm25",
        "name": "PM2.5 Concentration",
        "unit": "µg/m³",
        "description": "Fine particulate matter concentration.",
        "direction": "lower_is_better",
        "domain": "air_quality",
    },
    "temperature_c": {
        "id": "temperature_c",
        "name": "Average Temperature",
        "unit": "°C",
        "description": "City average ambient/surface temperature.",
        "direction": "lower_is_better",
        "domain": "urban_heat",
    },
    "forest_cover_pct": {
        "id": "forest_cover_pct",
        "name": "Forest Cover",
        "unit": "%",
        "description": "Share of city/region land area under forest cover.",
        "direction": "higher_is_better",
        "domain": "forestry",
    },
    "forest_loss_ha": {
        "id": "forest_loss_ha",
        "name": "Annual Forest Loss",
        "unit": "hectares/year",
        "description": "Hectares of forest lost per year (deforestation + degradation).",
        "direction": "lower_is_better",
        "domain": "forestry",
    },
    "carbon_sequestration": {
        "id": "carbon_sequestration",
        "name": "Carbon Sequestration",
        "unit": "million tonnes CO2e/year",
        "description": "CO2 removed from the atmosphere by forests/vegetation per year.",
        "direction": "higher_is_better",
        "domain": "forestry",
    },
    "water_availability_pct": {
        "id": "water_availability_pct",
        "name": "Water Availability",
        "unit": "%",
        "description": "Share of demand reliably met by available water supply.",
        "direction": "higher_is_better",
        "domain": "water_security",
    },
    "groundwater_level": {
        "id": "groundwater_level",
        "name": "Groundwater Level",
        "unit": "index (0-100, higher = healthier aquifer)",
        "description": "Relative groundwater/aquifer health index.",
        "direction": "higher_is_better",
        "domain": "water_security",
    },
    "renewable_pct": {
        "id": "renewable_pct",
        "name": "Renewable Energy Share",
        "unit": "%",
        "description": "Share of energy generation from renewable sources.",
        "direction": "higher_is_better",
        "domain": "renewable_energy",
    },
    "renewable_generation_gwh": {
        "id": "renewable_generation_gwh",
        "name": "Renewable Energy Generation",
        "unit": "GWh/year",
        "description": "Annual renewable electricity generation; requires a user-provided starting value.",
        "direction": "higher_is_better",
        "domain": "renewable_energy",
    },
    "energy_demand": {
        "id": "energy_demand",
        "name": "Energy Demand",
        "unit": "GWh/year",
        "description": (
            "City-wide electricity demand, including cooling load driven "
            "by urban heat."
        ),
        "direction": "lower_is_better",
        "domain": "renewable_energy",
    },
    "transport_emissions": {
        "id": "transport_emissions",
        "name": "Transport Emissions",
        "unit": "million tonnes CO2e/year",
        "description": "Greenhouse-gas emissions from the transport sector.",
        "direction": "lower_is_better",
        "domain": "sustainable_transport",
    },
    "biodiversity_index": {
        "id": "biodiversity_index",
        "name": "Biodiversity Index",
        "unit": "index (0-100)",
        "description": "Composite measure of ecosystem/species health.",
        "direction": "higher_is_better",
        "domain": "biodiversity",
    },
    "waste_tonnes": {
        "id": "waste_tonnes",
        "name": "Unmanaged Waste",
        "unit": "tonnes/year",
        "description": "Solid waste generated that is not segregated/recycled.",
        "direction": "lower_is_better",
        "domain": "waste_management",
    },
    "recycled_tonnes": {
        "id": "recycled_tonnes",
        "name": "Material Recycled",
        "unit": "tonnes/year",
        "description": "Annual material recovered for reuse or recycling; a measured city baseline is required for level targets.",
        "direction": "higher_is_better",
        "domain": "waste_management",
    },
    "segregated_households": {
        "id": "segregated_households",
        "name": "Households Separating Waste",
        "unit": "households",
        "description": "Households reached by source-separation collection; a measured baseline is required for level targets.",
        "direction": "higher_is_better",
        "domain": "waste_management",
    },
    "flood_risk": {
        "id": "flood_risk",
        "name": "Flood Risk",
        "unit": "index (0-100)",
        "description": "Composite flood exposure/vulnerability index.",
        "direction": "lower_is_better",
        "domain": "disaster_risk",
    },
    "drought_risk": {
        "id": "drought_risk",
        "name": "Drought Risk",
        "unit": "index (0-100)",
        "description": "Composite drought exposure/vulnerability index.",
        "direction": "lower_is_better",
        "domain": "disaster_risk",
    },
    "heat_risk": {
        "id": "heat_risk",
        "name": "Heat Risk",
        "unit": "index (0-100)",
        "description": "Composite extreme-heat exposure/vulnerability index.",
        "direction": "lower_is_better",
        "domain": "disaster_risk",
    },
    "employment_index": {
        "id": "employment_index",
        "name": "Employment Index",
        "unit": "index (0-100)",
        "description": "Composite employment/livelihood impact index (cross-cutting).",
        "direction": "higher_is_better",
        "domain": "climate_resilience",
    },
    "gdp_billion_usd": {
        "id": "gdp_billion_usd",
        "name": "GDP",
        "unit": "USD billion",
        "description": "City/regional gross domestic product (cross-cutting).",
        "direction": "higher_is_better",
        "domain": "climate_resilience",
    },
}


def is_valid_indicator(indicator_id: str) -> bool:
    return bool(indicator_id) and indicator_id in INDICATOR_REGISTRY


def indicators_for_domain(domain_id: str) -> List[str]:
    return [
        ind_id
        for ind_id, ind in INDICATOR_REGISTRY.items()
        if ind["domain"] == domain_id
    ]


# ============================================================
# TARGET TYPE HELPERS (percent change vs absolute level; unit families)
# ============================================================

PERCENT_DIRECTIONS = {"decrease", "increase"}
ABSOLUTE_DIRECTIONS = {"below", "above", "at_most", "at_least"}


def normalize_target_direction(
    direction: Optional[str],
    unit: Optional[str],
    indicator: Optional[str],
    goal_action: Optional[str] = None,
) -> Optional[str]:
    """
    One canonical vocabulary per target type — never mixed:
      percent  (relative change) -> decrease | increase
      absolute (a level)         -> below | above (strict) | at_most | at_least (inclusive)
    "reach"/"achieve" and unspecified directions are resolved from the user's
    verb, then from the indicator's own better/worse direction.
    """
    if unit is None:
        return None
    lower_is_better = None
    if indicator and indicator in INDICATOR_REGISTRY:
        lower_is_better = INDICATOR_REGISTRY[indicator]["direction"] == "lower_is_better"

    wants_down: Optional[bool] = None
    if direction in ("decrease", "below", "at_most"):
        wants_down = True
    elif direction in ("increase", "above", "at_least"):
        wants_down = False
    elif goal_action in ("reduce",):
        wants_down = True
    elif goal_action in ("increase",):
        wants_down = False
    elif lower_is_better is not None:
        wants_down = lower_is_better

    if wants_down is None:
        return None

    if unit == "percent":
        return "decrease" if wants_down else "increase"

    # absolute level: keep strictness if the user chose it
    if direction in ABSOLUTE_DIRECTIONS:
        return direction
    return "at_most" if wants_down else "at_least"


# Unit "families" so a target is only ever compared with an indicator it can
# actually be measured in (e.g. "1000 MW" can never be compared with renewable_pct).
def _unit_family(label: Optional[str]) -> Optional[str]:
    if not label:
        return None
    label = label.lower()
    if label in ("%", "percent"):
        return "percent"
    if "tonne" in label or label.startswith("mt"):
        return "emissions_mass"
    if "gwh" in label:
        return "energy"
    if "hectare" in label:
        return "area"
    if label in ("mw", "gw", "kw"):
        return "power_capacity"
    if "c" == label.replace("°", "") or "degree" in label:
        return "temperature"
    if "µg" in label or "ug/" in label:
        return "concentration"
    return label


def indicator_unit_family(indicator: Optional[str]) -> Optional[str]:
    if not indicator or indicator not in INDICATOR_REGISTRY:
        return None
    unit = INDICATOR_REGISTRY[indicator]["unit"].lower()
    if unit == "%":
        return "percent"
    if "tonnes" in unit:
        return "emissions_mass"
    if "hectares" in unit:
        return "area"
    if "gwh" in unit:
        return "energy"
    if "hectare" in unit:
        return "area"
    if unit == "°c":
        return "temperature"
    if "µg" in unit:
        return "concentration"
    if unit == "aqi":
        return "aqi"
    return "other"


def target_unit_compatible(indicator: Optional[str], unit_label: Optional[str]) -> bool:
    """True when no unit label was given (a bare number) or it matches the indicator's units."""
    family = _unit_family(unit_label)
    if family is None or family == "percent":
        # a bare number is read in the indicator's own unit; "%" is a
        # relative change for percent targets and a level only for % indicators
        return True
    return family == indicator_unit_family(indicator)
