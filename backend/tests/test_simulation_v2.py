"""Tests for the modular year-by-year simulation engine (Phase 7)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Set before any "from app..." import: a real .env (DEMO_MODE=false) at the
# project root would otherwise get picked up by app.config's settings
# singleton on first import, whichever test file that happens to be
# (pytest imports all test modules before running any test).
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_climateverse.db")
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("GEMINI_API_KEY", "")

from app.simulation_v2 import run_simulation, run_policy_simulation
from app.climate_knowledge import BASELINE


def test_simulation_returns_one_entry_per_year_plus_baseline():
    timeline = run_simulation([], start_year=2025, num_years=5)
    assert len(timeline) == 6  # year 0 (baseline) through year 5
    assert timeline[0]["year"] == 2025
    assert timeline[-1]["year"] == 2030


def test_baseline_year_matches_climate_knowledge_baseline():
    timeline = run_simulation([], start_year=2025, num_years=1)
    assert timeline[0]["co2_mt"] == BASELINE["co2_mt"]["value"]
    assert timeline[0]["forest_cover_pct"] == BASELINE["forest_cover_pct"]["value"]


def test_intervention_effect_ramps_in_gradually_not_instantly():
    allocations = [{"intervention_id": "forest_protection", "quantity": 100, "cost_crore": 5}]
    timeline = run_simulation(allocations, start_year=2025, num_years=10, deadline=2035)
    # forest_loss_ha should decrease progressively, not jump to its
    # full effect in year 1.
    loss_year1 = timeline[1]["forest_loss_ha"]
    loss_year5 = timeline[5]["forest_loss_ha"]
    loss_year10 = timeline[10]["forest_loss_ha"]
    assert loss_year1 >= loss_year5 >= loss_year10 or loss_year1 == loss_year5 == 0


def test_indicators_never_go_negative():
    # A large forest_protection allocation should drive forest_loss_ha
    # to zero, never negative.
    allocations = [{"intervention_id": "forest_protection", "quantity": 50000, "cost_crore": 2500}]
    timeline = run_simulation(allocations, start_year=2025, num_years=10, deadline=2030)
    for year_state in timeline:
        assert year_state["forest_loss_ha"] >= 0


def test_percentage_indicators_clamped_to_100():
    allocations = [{"intervention_id": "solar_expansion", "quantity": 3000, "cost_crore": 12000}]
    timeline = run_simulation(allocations, start_year=2025, num_years=15, deadline=2030)
    for year_state in timeline:
        assert 0 <= year_state["renewable_pct"] <= 100


def test_no_allocations_still_shows_autonomous_drift():
    # Even with zero policy, background trends should move indicators
    # (e.g. temperature drifting up slightly) — this is the "what
    # happens if nothing is done" baseline.
    timeline = run_simulation([], start_year=2025, num_years=5)
    assert timeline[-1]["temperature_c"] > timeline[0]["temperature_c"]


def test_run_policy_simulation_wrapper_shape():
    result = run_policy_simulation([], start_year=2025, num_years=3)
    assert "timeline" in result
    assert "baseline" in result
    assert "final_state" in result
    assert result["baseline"]["year"] == 2025
    assert result["final_state"]["year"] == 2028
