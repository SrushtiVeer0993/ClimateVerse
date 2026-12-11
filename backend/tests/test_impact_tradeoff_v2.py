"""Tests for the Multi-domain Impact Engine (Phase 8) and Trade-off Engine (Phase 10)."""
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

from app.simulation_v2 import run_simulation
from app.impact_engine_v2 import compute_full_impact
from app.tradeoff_engine import analyze_tradeoffs


ALLOCATIONS = [
    {"intervention_id": "forest_protection", "quantity": 2000, "cost_crore": 100, "unit": "hectares_protected"},
    {"intervention_id": "reforestation", "quantity": 1250, "cost_crore": 100, "unit": "hectares_restored"},
]


def _simulate():
    return run_simulation(ALLOCATIONS, start_year=2025, num_years=10, deadline=2035)


def test_impact_engine_reports_target_and_co_benefits():
    timeline = _simulate()
    impact = compute_full_impact(
        timeline, ALLOCATIONS, target_indicator="forest_loss_ha", target_value=30, target_unit="percent"
    )
    assert impact["target_impact"]["indicator"] == "forest_loss_ha"
    assert impact["target_impact"]["baseline"] == 500
    # Not just the target metric — co-benefits computed too.
    assert len(impact["co_benefits"]) > 0
    co_benefit_ids = {c["indicator"] for c in impact["co_benefits"]}
    assert "biodiversity_index" in co_benefit_ids


def test_impact_engine_never_hides_worsened_co_benefits():
    timeline = _simulate()
    impact = compute_full_impact(timeline, ALLOCATIONS, target_indicator="forest_loss_ha", target_value=30)
    # worsened_co_benefits + improved_co_benefits should account for
    # every co-benefit (nothing silently dropped).
    total = len(impact["improved_co_benefits"]) + len(impact["worsened_co_benefits"])
    non_zero = [c for c in impact["co_benefits"] if c["direction"] != "unchanged"]
    assert total == len(non_zero)


def test_impact_engine_honest_zero_progress_when_target_untouched():
    timeline = _simulate()
    # smart_irrigation doesn't affect forest_loss_ha at all.
    unrelated_allocations = [{"intervention_id": "smart_irrigation", "quantity": 100, "cost_crore": 6, "unit": "hectares_covered"}]
    unrelated_timeline = run_simulation(unrelated_allocations, start_year=2025, num_years=10)
    impact = compute_full_impact(
        unrelated_timeline, unrelated_allocations, target_indicator="forest_loss_ha", target_value=30, target_unit="percent"
    )
    assert impact["target_impact"]["target_status"] == "projected_target_not_achieved"
    assert impact["target_impact"]["absolute_change"] == 0.0


def test_tradeoff_engine_populates_all_four_sections():
    timeline = _simulate()
    impact = compute_full_impact(timeline, ALLOCATIONS, target_indicator="forest_loss_ha", target_value=30, current_budget=200)
    candidate = {
        "name": "Test Policy", "allocations": ALLOCATIONS, "total_cost_crore": 200,
        "validation": {"issues": []},
    }
    result = analyze_tradeoffs(candidate, impact)
    assert set(result.keys()) == {"benefits", "costs", "risks", "trade_offs"}
    assert result["costs"]["financial_cost_crore"] == 200
    assert len(result["costs"]["resource_requirements"]) == 2
    assert result["trade_offs"]  # never empty


def test_tradeoff_engine_never_hides_environmental_side_effects():
    timeline = _simulate()
    impact = compute_full_impact(timeline, ALLOCATIONS, target_indicator="forest_loss_ha", target_value=30)
    candidate = {"name": "Test", "allocations": ALLOCATIONS, "total_cost_crore": 200, "validation": {"issues": []}}
    result = analyze_tradeoffs(candidate, impact)
    # We know from manual testing that forest_cover_pct/water_availability_pct
    # worsen for this exact allocation (autonomous drift > small effect).
    if impact["worsened_co_benefits"]:
        assert result["risks"]["environmental_side_effects"]


def test_tradeoff_engine_implementation_difficulty_reflects_capacity_use():
    timeline = _simulate()
    impact = compute_full_impact(timeline, ALLOCATIONS, target_indicator="forest_loss_ha", target_value=30)
    small_candidate = {"name": "Small", "allocations": ALLOCATIONS, "total_cost_crore": 200, "validation": {"issues": []}}
    result = analyze_tradeoffs(small_candidate, impact)
    # 2000/50000 and 1250/30000 are both well under 30% -> "low"
    assert result["risks"]["implementation_difficulty"] == "low"
