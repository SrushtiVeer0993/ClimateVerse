"""Tests for Copilot's new structured_requirement (Phase 3, 4)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Set before any "from app..." import: a real .env (DEMO_MODE=false) at
# the project root would otherwise get picked up by app.config's
# settings singleton on first import, whichever test file that happens
# to be (pytest imports all test modules before running any test).
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_climateverse.db")
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("GEMINI_API_KEY", "")

from app.copilot import analyze_message, assess_requirement, merge_requirements


def test_co2_request_resolves_domain_and_indicator():
    result = analyze_message("I want to reduce CO2 emissions by 30%.")
    req = result["structured_requirement"]
    assert result["target"] is None
    assert req["domain"] == "carbon_emissions"
    assert req["goal"]["indicator"] == "co2_mt"
    assert req["goal"]["action"] == "reduce"
    assert req["goal"]["target_value"] is None
    assert req["goal"]["target_unit"] is None


def test_deforestation_request_resolves_forest_loss_not_forest_cover():
    # Regression: "deforestation" contains "forestation" as a substring
    # — must not be misdetected as an afforestation/cover request.
    result = analyze_message("I want to reduce deforestation by 30%.")
    req = result["structured_requirement"]
    assert req["domain"] == "forestry"
    assert req["goal"]["indicator"] == "forest_loss_ha"
    assert req["goal"]["action"] == "reduce"


def test_water_availability_request():
    result = analyze_message("I want to improve water availability.")
    req = result["structured_requirement"]
    assert req["domain"] == "water_security"
    assert req["goal"]["indicator"] == "water_availability_pct"


def test_urban_heat_request_recognized_despite_no_legacy_keyword_support():
    # The OLD keyword map never had an "urban heat" concept — this only
    # works because of the Phase-3 registry-aware keyword extension.
    result = analyze_message("I want to reduce urban heat.")
    req = result["structured_requirement"]
    assert req["domain"] == "urban_heat"
    assert req["goal"]["indicator"] == "temperature_c"
    # A goal is not an intervention request.
    assert req["requested_interventions"] == []


def test_casual_message_does_not_invent_a_policy():
    # TEST 5 (spec section 29): "Namaste" must not invent a city,
    # target, budget, deadline, or policy.
    result = analyze_message("Namaste")
    assert result["intent"] == "ambiguous"
    req = result["structured_requirement"]
    assert req["domain"] is None
    assert req["goal"]["target_value"] is None
    assert req["budget"] is None
    assert req["requested_interventions"] == []


def test_budget_and_deadline_and_named_interventions_extracted():
    result = analyze_message(
        "I want to reduce deforestation by 30% using forest protection and "
        "reforestation with 200 crore by 2035."
    )
    req = result["structured_requirement"]
    assert req["budget"]["value"] == 200
    assert req["deadline"] == 2035
    assert "forest_protection" in req["requested_interventions"]
    assert "reforestation" in req["requested_interventions"]


def test_goal_only_request_names_no_interventions():
    # Spec example: "reduce CO2 by 30% in Pune with 500 crore by 2035" ->
    # requested_interventions == []. Goal words must not be mistaken for
    # interventions the user asked for.
    result = analyze_message(
        "I want to reduce CO2 emissions by 30% in Pune with a budget of 500 crore by 2035."
    )
    req = result["structured_requirement"]
    assert req["requested_interventions"] == []
    assert req["goal"]["target_value"] is None
    assert req["budget"]["value"] == 500
    assert req["deadline"] == 2035
    assert req["location"] == "Pune"


def test_only_explicitly_named_interventions_are_requested():
    result = analyze_message("Reduce CO2 emissions using solar and EV with 300 crore.")
    req = result["structured_requirement"]
    assert set(req["requested_interventions"]) == {"solar_expansion", "ev_adoption"}


def test_absolute_baseline_and_target_are_kept_separate():
    req = analyze_message(
        "Reduce unmanaged waste in Pune from 210,000 tonnes/year to 150,000 tonnes/year by 2040."
    )["structured_requirement"]
    assert req["goal"]["indicator"] == "waste_tonnes"
    assert req["goal"]["baseline_value"] == 210000
    assert req["goal"]["baseline_source"] == "user_provided"
    assert req["goal"]["target_value"] == 150000
    assert req["goal"]["target_unit"] == "absolute"
    assert req["goal"]["target_unit_label"] == "tonnes/year"


def test_budget_only_mode_is_ready_without_a_target():
    req = analyze_message("Reduce unmanaged waste with a budget of 200 crore.")["structured_requirement"]
    status = assess_requirement(req)
    assert req["goal"]["target_value"] is None
    assert status["ready_to_build"] is True


def test_budget_first_then_absolute_target_keeps_both_turns():
    first = analyze_message("Reduce unmanaged waste with a budget of 200 crore.")["structured_requirement"]
    later = analyze_message("from 210,000 tonnes/year to 150,000 tonnes/year")["structured_requirement"]
    merged = merge_requirements(first, later)
    assert merged["budget"]["value"] == 200
    assert merged["goal"]["baseline_value"] == 210000
    assert merged["goal"]["target_value"] == 150000


def test_renewable_generation_uses_gwh_and_user_starting_value():
    goal = analyze_message(
        "Increase renewable energy generation in Pune from 500 GWh/year to 800 GWh/year."
    )["structured_requirement"]["goal"]
    assert goal["indicator"] == "renewable_generation_gwh"
    assert goal["baseline_value"] == 500
    assert goal["target_value"] == 800
    assert goal["target_unit_label"] == "GWh/year"


def test_absolute_change_is_calculated_from_available_baseline():
    goal = analyze_message("Reduce CO2 emissions by 2 million tonnes/year.")["structured_requirement"]["goal"]
    assert goal["baseline_value"] == 28.5
    assert goal["baseline_source"] == "model_assumption"
    assert goal["desired_change_value"] == 2
    assert goal["target_value"] == 26.5
    assert goal["target_unit_label"] == "million tonnes/year"


def test_change_without_baseline_asks_for_starting_value_then_remembers_change():
    from app.copilot import assess_requirement
    first = analyze_message("Increase renewable energy generation by 100 GWh/year.")["structured_requirement"]
    assert first["goal"]["target_value"] is None
    assert "baseline" in assess_requirement(first)["missing_keys"]
    follow_up = analyze_message("baseline is 500 GWh/year")["structured_requirement"]
    merged = merge_requirements(first, follow_up)
    assert merged["goal"]["baseline_value"] == 500
    assert merged["goal"]["target_value"] == 600


def test_named_intervention_without_goal_infers_domain():
    result = analyze_message("Install cool roofs across the city")
    req = result["structured_requirement"]
    assert req["requested_interventions"] == ["cool_roofs"]
    assert req["domain"] == "urban_heat"
    assert req["goal"]["indicator"] == "temperature_c"
