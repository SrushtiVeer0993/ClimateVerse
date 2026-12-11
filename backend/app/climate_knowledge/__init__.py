"""
Climate knowledge registry.

This package is the SINGLE authoritative source of what ClimateVerse
understands and can model:

- domains.py       -> climate domains (forestry, water_security, ...)
- indicators.py     -> indicators ClimateVerse can measure/target
- interventions_data.py -> interventions ClimateVerse can simulate,
                           with real-world implementation units and
                           documented (model-assumption) impact
                           coefficients

These Python modules are DATA, not calculation logic. They are seeded
into the database (see seed.py) so they can be queried/extended without
code changes, and imported directly by app code (Copilot validation,
Policy Engine, docs generation) as the in-memory source of truth.

IMPORTANT: the actual simulation formulas that consume these
coefficients live in app/simulation/*, never here and never in the
database (see ADR note in app/simulation/__init__.py once that
package exists).
"""

from app.climate_knowledge.domains import CLIMATE_DOMAINS, is_valid_domain
from app.climate_knowledge.indicators import (
    INDICATOR_REGISTRY,
    is_valid_indicator,
    indicators_for_domain,
    normalize_target_direction,
    target_unit_compatible,
    indicator_unit_family,
)
from app.climate_knowledge.interventions_data import (
    INTERVENTION_REGISTRY,
    normalize_intervention_id,
    interventions_for_domain,
    interventions_for_indicator,
)
from app.climate_knowledge.baseline import BASELINE, get_baseline

__all__ = [
    "CLIMATE_DOMAINS",
    "is_valid_domain",
    "INDICATOR_REGISTRY",
    "is_valid_indicator",
    "indicators_for_domain",
    "normalize_target_direction",
    "target_unit_compatible",
    "indicator_unit_family",
    "INTERVENTION_REGISTRY",
    "normalize_intervention_id",
    "interventions_for_domain",
    "interventions_for_indicator",
    "BASELINE",
    "get_baseline",
]
