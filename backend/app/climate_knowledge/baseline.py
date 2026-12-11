"""
Baseline indicator values.

Structured per the spec: every baseline carries its own unit, year and
source_type rather than being a bare number, so the frontend/API can
always disclose that these are synthetic, Pune-inspired DEMO figures —
not measured real-world data. See docs/ASSUMPTIONS.md.

Consumed by app/policy_engine_v2.py to project candidate-policy impact
(baseline + effect) before the full year-by-year Simulation Engine
(Phase 7) exists; that engine will read these same baselines.
"""
from typing import Any, Dict, TypedDict


class BaselineEntry(TypedDict):
    value: float
    unit: str
    year: int
    source_type: str


BASELINE: Dict[str, BaselineEntry] = {
    "co2_mt": {"value": 28.5, "unit": "million tonnes CO2e/year", "year": 2025, "source_type": "model_assumption"},
    "aqi": {"value": 168, "unit": "AQI", "year": 2025, "source_type": "model_assumption"},
    "pm25": {"value": 62, "unit": "µg/m³", "year": 2025, "source_type": "model_assumption"},
    "temperature_c": {"value": 27.5, "unit": "°C", "year": 2025, "source_type": "model_assumption"},
    "forest_cover_pct": {"value": 21.0, "unit": "%", "year": 2025, "source_type": "model_assumption"},
    "forest_loss_ha": {"value": 500, "unit": "hectares/year", "year": 2025, "source_type": "model_assumption"},
    "carbon_sequestration": {"value": 1.2, "unit": "million tonnes CO2e/year", "year": 2025, "source_type": "model_assumption"},
    "water_availability_pct": {"value": 68, "unit": "%", "year": 2025, "source_type": "model_assumption"},
    "groundwater_level": {"value": 55, "unit": "index (0-100)", "year": 2025, "source_type": "model_assumption"},
    "renewable_pct": {"value": 18, "unit": "%", "year": 2025, "source_type": "model_assumption"},
    "energy_demand": {"value": 9800, "unit": "GWh/year", "year": 2025, "source_type": "model_assumption"},
    "transport_emissions": {"value": 6.4, "unit": "million tonnes CO2e/year", "year": 2025, "source_type": "model_assumption"},
    "biodiversity_index": {"value": 42, "unit": "index (0-100)", "year": 2025, "source_type": "model_assumption"},
    "waste_tonnes": {"value": 210000, "unit": "tonnes/year", "year": 2025, "source_type": "model_assumption"},
    "flood_risk": {"value": 38, "unit": "index (0-100)", "year": 2025, "source_type": "model_assumption"},
    "drought_risk": {"value": 33, "unit": "index (0-100)", "year": 2025, "source_type": "model_assumption"},
    "heat_risk": {"value": 45, "unit": "index (0-100)", "year": 2025, "source_type": "model_assumption"},
    "employment_index": {"value": 58, "unit": "index (0-100)", "year": 2025, "source_type": "model_assumption"},
    "gdp_billion_usd": {"value": 92, "unit": "USD billion", "year": 2025, "source_type": "model_assumption"},
}


def get_baseline(indicator_id: str) -> Dict[str, Any]:
    return BASELINE.get(indicator_id, {})
