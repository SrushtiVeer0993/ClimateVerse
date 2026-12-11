"""Tests for the new dynamic Policy Engine (Phase 5, 6, 9)."""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Set before any "from app..." import: a real .env (DEMO_MODE=false) at the
# project root would otherwise get picked up by app.config's settings
# singleton on first import, whichever test file that happens to be
# (pytest imports all test modules before running any test).
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_climateverse.db")
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("GEMINI_API_KEY", "")

from app.policy_engine_v2 import (
    _primary_coefficient,
    validate_requirement,
    determine_feasible_quantity,
    generate_candidate_policies,
    evaluate_target_status,
    project_indicator_changes,
    estimate_required_budget,
)
from app.implementation_planner import (
    build_implementation_plan,
    build_kpis,
    enrich_implementation_plan_with_ollama,
    _target_kpi,
)


def test_validate_requirement_rejects_missing_domain():
    result = validate_requirement({})
    assert result["ok"] is False


def test_validate_requirement_accepts_valid_domain():
    result = validate_requirement({"domain": "forestry"})
    assert result["ok"] is True
    assert "forest_protection" in result["pool"]


def test_budget_only_ranking_uses_affordability_efficiency_and_benefits():
    req = {
        "domain": "waste_management",
        "goal": {"indicator": "waste_tonnes", "target_value": None},
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
    }
    result = generate_candidate_policies(req)
    assert result["supported"] is True
    candidates = result["candidates"]
    assert candidates
    assert all(p["ranking"]["ranking_mode"] == "budget_only" for p in candidates)
    assert all("goal_progress" not in p["ranking"]["weights"] for p in candidates)
    assert all(p["budget"] == 200 for p in candidates)


def test_user_baseline_is_used_for_gwh_projection():
    impact = project_indicator_changes(
        [{"intervention_id": "solar_expansion", "quantity": 10, "cost_crore": 40}],
        {"renewable_generation_gwh": 500},
    )["renewable_generation_gwh"]
    assert impact["baseline"] == 500
    assert impact["projected"] == 517.5
    assert impact["absolute_change"] == 17.5


def test_validate_requirement_cross_cutting_co2_domain():
    # carbon_emissions has no interventions of its own; must fall back
    # to interventions affecting co2_mt.
    result = validate_requirement(
        {"domain": "carbon_emissions", "goal": {"indicator": "co2_mt"}}
    )
    assert result["ok"] is True
    assert len(result["pool"]) > 0


def test_validate_requirement_unsupported_intervention_is_rejected_not_substituted():
    # TEST 6 (spec section 29): unsupported intervention must return
    # supported:false, never silently fall back to the domain's full set.
    result = validate_requirement(
        {"domain": "forestry", "unsupported_requests": ["quantum_teleportation"]}
    )
    assert result["ok"] is False
    assert "quantum_teleportation" in result["reason"]


def test_determine_feasible_quantity_caps_at_max():
    alloc = determine_feasible_quantity("forest_protection", allocated_budget_crore=1_000_000)
    assert alloc["quantity"] <= 50000  # forest_protection's max_quantity
    assert alloc["capped_by_max_capacity"] is True


def test_determine_feasible_quantity_scales_with_budget():
    small = determine_feasible_quantity("forest_protection", allocated_budget_crore=10)
    large = determine_feasible_quantity("forest_protection", allocated_budget_crore=100)
    assert large["quantity"] > small["quantity"]
    assert large["cost_crore"] > small["cost_crore"]


def test_determine_feasible_quantity_default_deployment_without_budget():
    alloc = determine_feasible_quantity("forest_protection", allocated_budget_crore=None)
    assert alloc["quantity"] > 0
    assert alloc["assumption"] is not None


# ---- TEST 1-4: the four required domain workflows (spec section 35) ----

def test_workflow_a_co2_reduction():
    req = {
        "domain": "carbon_emissions",
        "goal": {"action": "reduce", "indicator": "co2_mt", "target_value": 30, "target_unit": "percent"},
        "budget": {"value": 500, "currency": "INR", "unit": "crore"},
    }
    result = generate_candidate_policies(req)
    assert result["supported"] is True
    assert len(result["candidates"]) >= 1


def test_workflow_b_deforestation():
    req = {
        "domain": "forestry",
        "goal": {"action": "reduce", "indicator": "forest_loss_ha", "target_value": 30, "target_unit": "percent"},
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
        "requested_interventions": ["forest_protection", "reforestation"],
    }
    result = generate_candidate_policies(req)
    assert result["supported"] is True
    strategies = {c["strategy"] for c in result["candidates"]}
    assert "user_requested" in strategies


def test_workflow_c_water_availability():
    req = {"domain": "water_security", "goal": {"action": "improve", "indicator": "water_availability_pct"}}
    result = generate_candidate_policies(req)
    assert result["supported"] is True
    # The three water-domain interventions must be reachable (via
    # domain membership); other domains' interventions with a
    # secondary water effect (e.g. forest_protection) may also appear
    # since water_availability_pct is cross-cutting — that's expected,
    # not a bug.
    all_interventions = {a["intervention_id"] for c in result["candidates"] for a in c["allocations"]}
    assert {"rainwater_harvesting", "wastewater_recycling", "smart_irrigation"} & all_interventions


def test_workflow_d_urban_heat():
    req = {"domain": "urban_heat", "goal": {"action": "reduce", "indicator": "temperature_c"}}
    result = generate_candidate_policies(req)
    assert result["supported"] is True
    all_interventions = {a["intervention_id"] for c in result["candidates"] for a in c["allocations"]}
    assert all_interventions <= {"urban_tree_planting", "cool_roofs"}


def test_candidate_diversity_within_spec_range():
    # Spec: ~5-8 diverse candidates per request.
    req = {
        "domain": "forestry",
        "goal": {"action": "reduce", "indicator": "forest_loss_ha", "target_value": 30, "target_unit": "percent"},
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
    }
    result = generate_candidate_policies(req, num_candidates=8)
    assert 1 <= len(result["candidates"]) <= 8
    # No duplicate strategies: the same actions only at a clearly different spend.
    signatures = [(tuple(sorted(a["intervention_id"] for a in c["allocations"])), round(c["total_cost_crore"], -1))
                  for c in result["candidates"]]
    assert len(signatures) == len(set(signatures))
    ranks = [c["ranking"]["rank"] for c in result["candidates"]]
    assert ranks[0] == 1
    assert ranks == sorted(ranks)
    assert all(
        candidate["ranking"]["score"] == previous["ranking"]["score"]
        for candidate, previous in zip(result["candidates"], result["candidates"][1:])
        if candidate["ranking"]["rank"] == previous["ranking"]["rank"]
    )
    assert result["candidates"][0]["ranking"]["reason"].startswith("Highest overall fit")
    for candidate in result["candidates"][1:]:
        reason = candidate["ranking"]["reason"]
        assert any(
            phrase in reason
            for phrase in ("Ranks below", "Tied with")
        )


def test_no_hidden_single_score():
    req = {"domain": "forestry", "goal": {"indicator": "forest_loss_ha", "target_value": 30, "target_unit": "percent"}}
    result = generate_candidate_policies(req)
    for c in result["candidates"]:
        assert "score" not in c
        ev = c["evaluation"]
        # Multiple exposed dimensions, not one composite figure.
        assert set(ev.keys()) >= {
            "feasibility", "cost_crore", "target_achievement", "co_benefit_count",
        }


def test_ranking_score_and_comparisons_match_displayed_order():
    candidates = generate_candidate_policies({
        "domain": "carbon_emissions",
        "goal": {"indicator": "co2_mt", "target_value": 30, "target_unit": "percent"},
        "budget": {"value": 500, "currency": "INR", "unit": "crore"},
    })["candidates"]
    weights = candidates[0]["ranking"]["weights"]
    assert weights == {
        "goal_progress": 40,
        "budget_fit": 25,
        "cost_efficiency": 20,
        "additional_benefits": 10,
        "deadline_feasibility": 5,
    }
    scores = [candidate["ranking"]["score"] for candidate in candidates]
    assert scores == sorted(scores, reverse=True)
    for index, candidate in enumerate(candidates):
        ranking = candidate["ranking"]
        if index:
            assert ranking["rank"] >= candidates[index - 1]["ranking"]["rank"]
            if ranking["score"] == candidates[index - 1]["ranking"]["score"]:
                assert ranking["rank"] == candidates[index - 1]["ranking"]["rank"]
        assert ranking["score"] == round(sum(
            ranking["components"][key] * weight / 100
            for key, weight in weights.items()
        ), 2)
        assert ranking["deadline_assessment"].startswith("Not individually modelled")
        if index:
            assert ranking["comparison_above"]
        if index < len(candidates) - 1:
            assert ranking["comparison_below"]


def test_target_progress_matches_modelled_direction_and_can_exceed_target():
    from app.implementation_planner import target_progress
    policy = {
        "target": 20,
        "target_unit": "percent",
        "target_direction": "decrease",
        "target_status": {"target_status": "projected_target_achieved"},
        "primary_impact": {"percentage_change": -30},
    }
    assert target_progress(policy) == 150

    absolute_policy = {
        "target": 40,
        "target_unit": "absolute",
        "target_direction": "at_most",
        "target_status": {"target_status": "projected_target_achieved"},
        "primary_impact": {
            "baseline": 35,
            "projected": 35,
            "percentage_change": 0,
        },
    }
    assert target_progress(absolute_policy) == 100


def test_gemini_only_adds_a_checked_explanation_to_the_deterministic_plan(monkeypatch):
    requirement = {
        "domain": "waste_management",
        "goal": {"indicator": "waste_tonnes", "target_value": 25, "target_unit": "percent"},
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
        "deadline": 2035,
        "location": "Pune",
        "requested_interventions": ["recycling"],
    }
    candidates = generate_candidate_policies(requirement)["candidates"]
    candidate = next(c for c in candidates if "recycling" in c["interventions"])
    from app.config import settings
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    captured_prompts = []
    def fake_gemini(prompt, **kwargs):
        captured_prompts.append(prompt)
        return {"how_it_works": "The facility sorts recyclable materials and prepares them for recovery."}
    monkeypatch.setattr("app.copilot.call_gemini_json", fake_gemini)
    policy = {
        **candidate,
        "policy_id": "policy-one",
        "structured_requirement": requirement,
    }
    plan = build_implementation_plan(policy)
    enriched = enrich_implementation_plan_with_ollama(plan, policy, requirement)

    assert enriched["generated_by"]["gemini_plan"] is True
    assert enriched["generated_by"]["gemini_plan_status"] == "generated"
    assert len(enriched["implementation_phases"]) == 5
    assert "recycling" in captured_prompts[0].lower()
    assert "Pune" not in captured_prompts[0]
    assert "200" not in captured_prompts[0] and "2035" not in captured_prompts[0]
    assert enriched["implementation_phases"] == plan["implementation_phases"]
    assert enriched["executive_summary"]["policy_objective"] == plan["executive_summary"]["policy_objective"]
    assert enriched["executive_summary"]["expected_outcome"] == plan["executive_summary"]["expected_outcome"]
    assert enriched["funding_breakdown"] == plan["funding_breakdown"]
    assert enriched["kpis"] == plan["kpis"]


def test_gemini_explanation_rejects_unverified_numeric_claims(monkeypatch):
    requirement = {"domain": "waste_management", "location": "Pune"}
    candidate = next(
        c for c in generate_candidate_policies(requirement)["candidates"]
        if "recycling" in c["interventions"]
    )
    from app.config import settings
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr("app.copilot.call_gemini_json", lambda *args, **kwargs: {
        "how_it_works": "The facility processes 999 tonnes of recyclable material."
    })
    policy = {**candidate, "policy_id": "policy-two", "structured_requirement": requirement}
    plan = enrich_implementation_plan_with_ollama(build_implementation_plan(policy), policy, requirement)

    assert plan["generated_by"]["gemini_plan"] is False
    assert plan["generated_by"]["gemini_plan_status"] == "failed"
    assert "999" not in " ".join(item["text"] for item in plan["implementation_phases"][0]["activities"])


def test_recycling_plan_has_five_stages_and_measurable_local_kpis():
    requirement = {
        "domain": "waste_management",
        "goal": {"indicator": "waste_tonnes", "target_value": 25, "target_unit": "percent"},
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
        "deadline": 2035,
        "location": "Pune",
        "requested_interventions": ["recycling"],
    }
    candidate = next(
        c for c in generate_candidate_policies(requirement)["candidates"]
        if c["interventions"] == ["recycling"]
    )
    policy = {**candidate, "structured_requirement": requirement}
    plan = build_implementation_plan(policy)

    assert [phase["name"] for phase in plan["implementation_phases"]] == [
        "Preparation and Baseline Assessment",
        "Infrastructure Setup",
        "Pilot Implementation",
        "Citywide Rollout",
        "Monitoring and Improvement",
    ]
    assert all(phase["activities"] and phase["milestones"] and phase["local_verification"] for phase in plan["implementation_phases"])
    kpis = build_kpis(candidate)
    assert any("Recycling capacity" in kpi["name"] for kpi in kpis)
    assert any("Waste diverted from landfill" in kpi["name"] for kpi in kpis)
    assert any("Operating cost per tonne recycled" == kpi["name"] for kpi in kpis)
    assert any("co2" in kpi["name"].lower() and "model projection" in kpi["basis"].lower() for kpi in kpis)
    assert plan["implementation_context"]["city_or_region"] == "Pune"
    assert plan["implementation_context"]["budget_crore"] == 200
    assert plan["implementation_context"]["deadline"] == 2035
    assert "recycling" in plan["executive_summary"]["strategy_summary"].lower()
    assert plan["executive_summary"]["policy_objective"] == candidate["objective"]
    assert "model estimate" in plan["executive_summary"]["expected_outcome"].lower()
    assert {item["category"] for item in plan["funding_breakdown"]["by_category"]} == {
        "infrastructure", "equipment", "staffing", "operations", "monitoring",
    }
    assert abs(
        sum(item["cost_crore"] for item in plan["funding_breakdown"]["by_category"])
        - plan["funding_breakdown"]["total_cost_crore"]
    ) < 1e-6


def test_implementation_timeline_is_not_stretched_to_a_distant_deadline():
    requirement = {
        "domain": "carbon_emissions",
        "goal": {"indicator": "co2_mt"},
        "deadline": 2045,
        "requested_interventions": ["solar_expansion"],
    }
    candidate = next(
        policy for policy in generate_candidate_policies(requirement)["candidates"]
        if policy["interventions"] == ["solar_expansion"]
    )
    plan = build_implementation_plan(candidate)
    phases = plan["implementation_phases"]
    assert phases[-1]["end_year"] < 2045
    assert phases[-1]["end_year"] - phases[0]["start_year"] <= 2
    assert "proposed schedule" in plan["timeline_assessment"].lower() and "not verified" in plan["timeline_assessment"].lower()


def test_implementation_deadline_does_not_compress_the_estimated_schedule():
    deadline = date.today().year + 1
    requirement = {
        "domain": "renewable_energy",
        "goal": {"indicator": "renewable_pct"},
        "deadline": deadline,
        "requested_interventions": ["solar_expansion"],
    }
    candidate = next(
        policy for policy in generate_candidate_policies(requirement)["candidates"]
        if policy["interventions"] == ["solar_expansion"]
    )
    plan = build_implementation_plan(candidate)
    phases = plan["implementation_phases"]

    assert phases[-1]["end_year"] > deadline
    assert "proposed schedule" in plan["timeline_assessment"].lower() and "not verified" in plan["timeline_assessment"].lower()


def test_waste_reduction_uses_actual_baseline_target_and_downward_projection():
    requirement = {
        "domain": "waste_management",
        "goal": {"indicator": "waste_tonnes", "action": "reduce", "target_direction": "below",
                 "target_value": 150000, "target_unit": "absolute", "target_unit_label": "tonnes/year",
                 "baseline_value": 210000, "baseline_source": "user_provided"},
        "requested_interventions": ["waste_segregation"],
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
        "location": "Pune",
    }
    result = generate_candidate_policies(requirement)
    policy = next(item for item in result["candidates"] if item["interventions"] == ["waste_segregation"])
    plan = build_implementation_plan(policy)
    kpi = next(item for item in plan["kpis"] if item["is_primary"])
    assert "Reduce" in policy["objective"] and "increase unmanaged waste" not in policy["objective"].lower()
    assert kpi["baseline"] == 210000 and kpi["target"] == 150000
    assert kpi["projected"] < kpi["baseline"]
    assert "150,000" in policy["objective"] or "150000" in policy["objective"]


def test_recycling_increase_uses_its_own_indicator_and_upward_projection():
    requirement = {
        "domain": "waste_management",
        "goal": {"indicator": "recycled_tonnes", "action": "increase", "target_direction": "above",
                 "target_value": 800, "target_unit": "absolute", "target_unit_label": "tonnes/year",
                 "baseline_value": 500, "baseline_source": "user_provided"},
        "requested_interventions": ["recycling"],
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
    }
    result = generate_candidate_policies(requirement)
    policy = next(item for item in result["candidates"] if item["interventions"] == ["recycling"])
    plan = build_implementation_plan(policy)
    kpi = next(item for item in plan["kpis"] if item["is_primary"])
    assert "Increase" in policy["objective"]
    assert kpi["baseline"] == 500 and kpi["target"] == 800 and kpi["projected"] > 500
    assert policy["goal_direction_aligned"] is True


def test_budget_only_plan_does_not_invent_target_or_target_achievement():
    requirement = {
        "domain": "waste_management",
        "goal": {"indicator": "waste_tonnes", "action": "reduce"},
        "requested_interventions": ["waste_segregation"],
        "budget": {"value": 40, "currency": "INR", "unit": "crore"},
    }
    result = generate_candidate_policies(requirement)
    policy = next(item for item in result["candidates"] if item["interventions"] == ["waste_segregation"])
    plan = build_implementation_plan(policy)
    assert policy["objective"] == "No specific target provided. This plan explores what can be achieved within your budget."
    assert plan["executive_summary"]["expected_outcome"] == policy["objective"]
    assert next(item for item in plan["kpis"] if item["is_primary"])["target"] is None


def test_combined_waste_policy_keeps_both_specific_playbooks_and_balanced_budget():
    requirement = {
        "domain": "waste_management", "goal": {"indicator": "waste_tonnes", "action": "reduce"},
        "requested_interventions": ["waste_segregation", "recycling"],
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
    }
    result = generate_candidate_policies(requirement)
    policy = next(item for item in result["candidates"] if set(item["interventions"]) == {"waste_segregation", "recycling"})
    plan = build_implementation_plan(policy)
    all_actions = " ".join(item["text"].lower() for phase in plan["implementation_phases"] for item in phase["activities"])
    assert "household" in all_actions and "wet" in all_actions and "dry" in all_actions
    assert "buyer" in all_actions or "market" in all_actions or "recovered material" in all_actions
    assert abs(sum(item["cost_crore"] for item in plan["funding_breakdown"]["by_category"]) - plan["funding_breakdown"]["total_cost_crore"]) < 1e-6


def test_primary_kpi_separates_baseline_target_and_projection():
    policy = {
        "primary_impact": {
            "indicator": "waste_tonnes",
            "baseline": 210000,
            "projected": 190000,
        },
        "target": 30,
        "target_unit": "percent",
        "target_direction": "decrease",
    }
    kpi = _target_kpi(policy)

    assert kpi["baseline"] == 210000
    assert kpi["target"] == 147000
    assert kpi["projected"] == 190000
    assert "model baseline" in kpi["basis"]
    assert "not a verified forecast" in kpi["projection_basis"]

    policy["target_direction"] = "increase"
    assert _target_kpi(policy)["target"] == 273000

    policy["target"] = None
    assert _target_kpi(policy)["target"] is None


def test_primary_kpi_preserves_absolute_target_and_incompatible_units():
    policy = {
        "primary_impact": {
            "indicator": "waste_tonnes",
            "baseline": 210000,
            "projected": 190000,
        },
        "target": 147000,
        "target_unit": "absolute",
        "target_direction": "at_most",
        "target_status": {"target_status": "projected_target_not_achieved"},
    }
    assert _target_kpi(policy)["target"] == 147000

    policy["target_status"]["target_status"] = "target_unit_incompatible"
    assert _target_kpi(policy)["target"] is None
    assert "incompatible" in _target_kpi(policy)["basis"]


def test_waste_segregation_plan_explains_the_full_process():
    requirement = {
        "domain": "waste_management",
        "goal": {
            "action": "reduce",
            "indicator": "waste_tonnes",
            "target_value": 25,
            "target_unit": "percent",
        },
        "location": "Pune",
        "deadline": 2035,
        "requested_interventions": ["waste_segregation"],
    }
    candidate = next(
        policy for policy in generate_candidate_policies(requirement)["candidates"]
        if policy["interventions"] == ["waste_segregation"]
    )
    candidate["structured_requirement"] = requirement
    plan = build_implementation_plan(candidate)
    phases = " ".join(
        item["text"]
        for phase in plan["implementation_phases"]
        for item in phase["activities"]
    ).lower()
    mechanism = plan["executive_summary"]["how_it_works"].lower()
    assert "wet and dry" in mechanism
    assert "separately" in phases and "process wet waste" in phases
    assert "pune" in plan["implementation_context"]["city_or_region"].lower()
    assert "25%" in plan["executive_summary"]["policy_objective"]
    assert all(
        "_" not in kpi["measurement_unit"]
        for kpi in plan["kpis"]
        if not kpi["indicator"]
    )


# ---- TEST 8/9: target achievement, with required-budget estimate ----

def test_target_achieved_status():
    impacts = {
        "forest_loss_ha": {
            "indicator": "forest_loss_ha", "baseline": 500, "projected": 340,
            "absolute_change": -160, "percentage_change": -32.0, "direction": "improved",
        }
    }
    status = evaluate_target_status("forest_loss_ha", 30, "percent", impacts)
    assert status["target_status"] == "projected_target_achieved"
    assert status["target_gap"] < 0


def test_target_not_achieved_status_with_required_budget_estimate():
    impacts = {
        "forest_loss_ha": {
            "indicator": "forest_loss_ha", "baseline": 500, "projected": 460,
            "absolute_change": -40, "percentage_change": -8.0, "direction": "improved",
        }
    }
    status = evaluate_target_status("forest_loss_ha", 30, "percent", impacts, current_budget=5)
    assert status["target_status"] == "projected_target_not_achieved"
    assert status["target_gap"] == 22.0
    # Spec section 28: show required budget if it can be calculated.
    assert status["required_budget_estimate_crore"] == round(5 * (30 / 8), 2)


def test_untouched_target_indicator_reports_honest_zero_progress():
    # If the policy's interventions don't touch the target indicator at
    # all, that's reported as zero progress — never silently omitted,
    # never claimed as achieved.
    impacts = {}  # policy doesn't touch the target indicator at all
    status = evaluate_target_status("forest_loss_ha", 30, "percent", impacts)
    assert status is not None
    assert status["absolute_change"] == 0.0
    assert status["target_status"] == "projected_target_not_achieved"


def test_estimate_required_budget_returns_none_when_zero_progress():
    assert estimate_required_budget(100, 30, 0.0) is None
    assert estimate_required_budget(None, 30, 10) is None


# ---- integration pass: diversity, dedupe, target-focused correctness ----

CO2_REQ = {
    "domain": "carbon_emissions",
    "goal": {"action": "reduce", "indicator": "co2_mt", "target_value": 30, "target_unit": "percent"},
    "budget": {"value": 500, "currency": "INR", "unit": "crore"},
}


def test_co2_goal_yields_six_to_eight_distinct_policies():
    result = generate_candidate_policies(CO2_REQ)
    candidates = result["candidates"]
    assert 6 <= len(candidates) <= 8
    # The same actions may appear twice only as genuinely different spend levels
    # (e.g. full budget vs a lean cost-efficient plan) — never at a similar cost.
    sets = [frozenset(a["intervention_id"] for a in c["allocations"]) for c in candidates]
    for i, a in enumerate(candidates):
        for j in range(i):
            if sets[i] == sets[j]:
                ca, cb = a["total_cost_crore"], candidates[j]["total_cost_crore"]
                assert abs(ca - cb) / max(ca, cb) > 0.05


def test_named_strategy_categories_come_from_real_interventions():
    names = {c["name"] for c in generate_candidate_policies(CO2_REQ)["candidates"]}
    assert any("Renewable Energy-Focused" in n for n in names)
    assert any("Clean Transport-Focused" in n for n in names)
    assert any("Balanced" in n for n in names)


def test_every_candidate_respects_the_budget():
    for c in generate_candidate_policies(CO2_REQ)["candidates"]:
        assert c["total_cost_crore"] <= 500 * 1.0001
        assert c["feasible"] is True


def test_requested_interventions_lead_but_alternatives_remain():
    req = {
        "domain": "forestry",
        "goal": {"action": "reduce", "indicator": "forest_loss_ha", "target_value": 30, "target_unit": "percent"},
        "budget": {"value": 200},
        "requested_interventions": ["forest_protection", "reforestation"],
    }
    candidates = generate_candidate_policies(req)["candidates"]
    # Ranking is by overall fit, so the requested mix is present but not forced to #1.
    requested = next(c for c in candidates if c["strategy"] == "user_requested")
    assert {a["intervention_id"] for a in requested["allocations"]} == {
        "forest_protection", "reforestation"
    }
    assert len(candidates) >= 6


def test_fewer_policies_when_registry_cannot_support_more():
    # urban_heat has only two interventions in the registry: fewer than
    # six is correct — never padded with fake alternatives.
    req = {"domain": "urban_heat", "goal": {"action": "reduce", "indicator": "temperature_c"}}
    candidates = generate_candidate_policies(req)["candidates"]
    assert 1 <= len(candidates) < 6
    for c in candidates:
        for a in c["allocations"]:
            assert a["intervention_id"] in ("urban_tree_planting", "cool_roofs")


def test_target_coefficient_never_borrows_an_unrelated_indicator():
    # forest_protection is PRIMARILY built for forest_loss_ha (0.8), but
    # its effect on water availability is the small secondary 0.0005.
    assert _primary_coefficient("forest_protection", "water_availability_pct") == 0.0005
    # flood_management has no declared effect on CO2 at all.
    assert _primary_coefficient("flood_management", "co2_mt") == 0.0
