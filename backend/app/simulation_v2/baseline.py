"""
Initial simulation state — year 0 of any run is always the
climate-knowledge baseline (app/climate_knowledge/baseline.py), which
is itself synthetic/Pune-inspired demo data (see docs/ASSUMPTIONS.md).

Kept as its own module (separate from state.py's generic mechanics)
per the project's suggested simulation/ package layout.
"""
from typing import Dict

from app.climate_knowledge import BASELINE


def initial_state() -> Dict[str, float]:
    return {indicator_id: entry["value"] for indicator_id, entry in BASELINE.items()}
