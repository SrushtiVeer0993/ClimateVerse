"""
Modular year-by-year Simulation Engine (Phase 7) — new registry-based
system, named simulation_v2 to avoid colliding with the existing
app/simulation.py module (the legacy single-file engine still used by
routers/simulation.py, agents.py, seed.py, impact_engine.py, and
policy_engine.py, which remains untouched).

See engine.py for the main entry points: run_simulation(),
run_policy_simulation().
"""
from app.simulation_v2.engine import run_simulation, run_policy_simulation

__all__ = ["run_simulation", "run_policy_simulation"]
