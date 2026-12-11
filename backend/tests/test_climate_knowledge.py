"""Tests for the climate-knowledge registries (Phase 1-3)."""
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

from app.climate_knowledge import (
    CLIMATE_DOMAINS,
    INDICATOR_REGISTRY,
    INTERVENTION_REGISTRY,
    is_valid_domain,
    is_valid_indicator,
    normalize_intervention_id,
    indicators_for_domain,
    interventions_for_domain,
    interventions_for_indicator,
    BASELINE,
)


def test_domain_count_in_expected_range():
    # Spec: ~10-12 climate domains.
    assert 10 <= len(CLIMATE_DOMAINS) <= 12


def test_indicator_count_in_expected_range():
    # Spec: ~15-25 indicators.
    assert 15 <= len(INDICATOR_REGISTRY) <= 25


def test_intervention_count_in_expected_range():
    # Spec: ~20 initial interventions.
    assert 18 <= len(INTERVENTION_REGISTRY) <= 25


def test_every_indicator_has_a_valid_home_domain():
    for indicator_id, definition in INDICATOR_REGISTRY.items():
        assert is_valid_domain(definition["domain"]), (
            f"{indicator_id} has an invalid domain {definition['domain']}"
        )


def test_every_indicator_direction_is_valid():
    for indicator_id, definition in INDICATOR_REGISTRY.items():
        assert definition["direction"] in ("lower_is_better", "higher_is_better")


def test_every_intervention_has_a_valid_domain():
    for i_id, definition in INTERVENTION_REGISTRY.items():
        assert is_valid_domain(definition["domain"]), f"{i_id} has invalid domain"


def test_every_intervention_impact_references_a_real_indicator():
    for i_id, definition in INTERVENTION_REGISTRY.items():
        assert definition["impacts"], f"{i_id} has no impacts"
        for impact in definition["impacts"]:
            assert is_valid_indicator(impact["indicator"]), (
                f"{i_id} impact references unknown indicator {impact['indicator']}"
            )
            assert impact["effect_type"] in ("increases", "decreases")
            assert impact["source_type"] == "model_assumption"


def test_every_intervention_has_exactly_one_primary_impact_or_more():
    for i_id, definition in INTERVENTION_REGISTRY.items():
        primaries = [i for i in definition["impacts"] if i["is_primary"]]
        assert len(primaries) >= 1, f"{i_id} has no primary impact"


def test_every_intervention_has_positive_cost_and_capacity():
    for i_id, definition in INTERVENTION_REGISTRY.items():
        assert definition["cost_per_unit_crore"] > 0
        assert definition["max_quantity"] > 0


def test_every_baseline_has_a_registered_indicator():
    for indicator_id in BASELINE:
        assert indicator_id in INDICATOR_REGISTRY


def test_every_indicator_has_a_baseline():
    for indicator_id in INDICATOR_REGISTRY:
        assert indicator_id in BASELINE, f"{indicator_id} missing a baseline"


def test_normalize_intervention_id_resolves_canonical_and_aliases():
    assert normalize_intervention_id("forest_protection") == "forest_protection"
    assert normalize_intervention_id("Forest Protection") == "forest_protection"
    assert normalize_intervention_id("protect_forest") == "forest_protection"
    assert normalize_intervention_id("tree_plantation") == "reforestation"


def test_normalize_intervention_id_never_substitutes_unknown_names():
    assert normalize_intervention_id("quantum_teleportation") is None
    assert normalize_intervention_id("") is None
    assert normalize_intervention_id(None) is None


def test_carbon_emissions_domain_has_no_interventions_of_its_own():
    # Deliberate: CO2 is a co-benefit of interventions in OTHER domains
    # (solar, EV, reforestation, ...), not its own domain — this is
    # exactly the "CO2 is one indicator among many" refactor.
    assert interventions_for_domain("carbon_emissions") == []


def test_co2_is_reachable_via_interventions_for_indicator():
    # Since carbon_emissions has no interventions of its own, the
    # Policy Engine must fall back to interventions_for_indicator to
    # find anything for a CO2 request.
    affecting = interventions_for_indicator("co2_mt")
    assert "solar_expansion" in affecting
    assert "ev_adoption" in affecting
    assert len(affecting) >= 3


def test_indicators_for_domain_matches_canonical_assignment():
    forestry_indicators = indicators_for_domain("forestry")
    assert "forest_loss_ha" in forestry_indicators
    assert "forest_cover_pct" in forestry_indicators
    assert "co2_mt" not in forestry_indicators
