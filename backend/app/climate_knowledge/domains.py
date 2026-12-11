"""
Climate domain registry.

A "domain" is one broad area of climate policy ClimateVerse can reason
about. CO2/carbon is ONE domain among these, not the default lens for
every request — see docs/ARCHITECTURE.md.

Each domain entry is deliberately minimal (id, name, description).
Which indicators and interventions belong to a domain is derived at
seed time from Indicator.domain and Intervention.domain_id, so there is
exactly one place (indicators.py / interventions_data.py) that assigns
an indicator or intervention to a domain — no duplicated mapping to
drift out of sync.
"""
from typing import Dict, TypedDict


class ClimateDomainDef(TypedDict):
    id: str
    name: str
    description: str


CLIMATE_DOMAINS: Dict[str, ClimateDomainDef] = {
    "carbon_emissions": {
        "id": "carbon_emissions",
        "name": "Carbon Emissions",
        "description": (
            "Greenhouse-gas emissions from energy, transport and industry, "
            "and interventions that reduce them."
        ),
    },
    "forestry": {
        "id": "forestry",
        "name": "Forestry",
        "description": (
            "Forest cover, deforestation, forest degradation, and carbon "
            "sequestration from trees."
        ),
    },
    "water_security": {
        "id": "water_security",
        "name": "Water Security",
        "description": (
            "Water availability, groundwater levels, and drought exposure."
        ),
    },
    "air_quality": {
        "id": "air_quality",
        "name": "Air Quality",
        "description": "Ambient air pollution (AQI, PM2.5) and public health impact.",
    },
    "renewable_energy": {
        "id": "renewable_energy",
        "name": "Renewable Energy",
        "description": (
            "Share of energy generation from renewable sources and grid "
            "energy demand."
        ),
    },
    "sustainable_transport": {
        "id": "sustainable_transport",
        "name": "Sustainable Transport",
        "description": (
            "Low-carbon mobility: electric vehicles, public transport and "
            "transport-sector emissions."
        ),
    },
    "urban_heat": {
        "id": "urban_heat",
        "name": "Urban Heat",
        "description": (
            "City temperature, urban heat-island effect, and heat exposure risk."
        ),
    },
    "biodiversity": {
        "id": "biodiversity",
        "name": "Biodiversity",
        "description": "Ecosystem and species health, habitat extent and protection.",
    },
    "waste_management": {
        "id": "waste_management",
        "name": "Waste Management",
        "description": "Solid-waste generation, segregation, and recycling capacity.",
    },
    "climate_resilience": {
        "id": "climate_resilience",
        "name": "Climate Resilience",
        "description": (
            "Cross-cutting adaptive capacity of the city to climate shocks "
            "(complements the more specific disaster_risk domain)."
        ),
    },
    "disaster_risk": {
        "id": "disaster_risk",
        "name": "Disaster Risk",
        "description": "Flood, drought and heat-related disaster exposure and preparedness.",
    },
    "agriculture": {
        "id": "agriculture",
        "name": "Agriculture",
        "description": (
            "Agricultural climate resilience — currently a thin domain, "
            "reserved for future indicators/interventions (crop resilience, "
            "irrigation efficiency) beyond the smart_irrigation intervention "
            "already modeled under water_security."
        ),
    },
}


def is_valid_domain(domain_id: str) -> bool:
    return bool(domain_id) and domain_id in CLIMATE_DOMAINS
