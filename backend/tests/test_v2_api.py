"""
API-level end-to-end tests for the new pipeline (Phase 12/13
persistence + routers), covering the remaining spec section 29
acceptance tests not already exercised at the unit level.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Same shared test DB/env pattern as tests/test_demo_mode.py (and every
# other new test file) — must be `setdefault`, not an unconditional
# set, since whichever test file pytest collects FIRST is what
# actually determines app.config's settings singleton; a later file's
# plain assignment would be too late to matter.
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_climateverse.db")
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("GEMINI_API_KEY", "")

import pytest
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    # NOTE: deliberately does NOT delete/recreate the db file here.
    # app.database.engine is a process-wide singleton — by the time
    # this fixture runs, tests/test_demo_mode.py's own session-scoped
    # `client` fixture may already be using the same underlying engine
    # against the same file (since settings, including DATABASE_URL,
    # are also a singleton resolved on first import across the whole
    # pytest session). Deleting the file here would pull it out from
    # under that still-open connection. seed()/seed_climate_knowledge()
    # are idempotent and every row this file's tests create uses a
    # fresh UUID, so sharing the file across test modules is safe.
    from app.main import app
    with TestClient(app) as c:
        yield c


def test_registries_are_seeded_and_queryable(client):
    r = client.get("/api/domains")
    assert r.status_code == 200
    assert len(r.json()) >= 10

    r = client.get("/api/indicators")
    assert r.status_code == 200
    assert len(r.json()) >= 15

    r = client.get("/api/interventions")
    assert r.status_code == 200
    assert len(r.json()) >= 18


def test_city_policy_selector_route_lists_policies_for_the_selected_city(client):
    city = next(city for city in client.get("/api/cities").json() if city["name"] == "Pune")

    response = client.get(f"/api/policies/city/{city['id']}")

    assert response.status_code == 200
    assert response.json()
    assert all(policy["id"] and policy["name"] for policy in response.json())


def test_geography_route_passes_through_the_live_data_provider(client, monkeypatch):
    from app.routers import digital_twin

    async def geography_for_city(city):
        return {"city": {"id": city.id, "name": city.name}, "features": []}

    monkeypatch.setattr(digital_twin, "get_city_geography", geography_for_city)
    city = next(city for city in client.get("/api/cities").json() if city["name"] == "Pune")

    response = client.get(f"/api/digital-twin/{city['id']}/geography")

    assert response.status_code == 200
    assert response.json()["city"] == {"id": city["id"], "name": "Pune"}


def test_policy_future_timeline_exposes_saved_policy_and_yearly_simulation(client):
    city = next(city for city in client.get("/api/cities").json() if city["name"] == "Pune")
    policies = client.get(f"/api/policies/city/{city['id']}").json()
    policy = next((item for item in policies if item["source"] == "v2"), policies[0])

    response = client.get(
        f"/api/digital-twin/{city['id']}/policy-impact",
        params={"policy_id": policy["id"]},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["policy_id"] == policy["id"]
    assert result["policy_name"] == policy["name"]
    assert isinstance(result["policy_description"], str)
    assert "budget_crore" in result
    assert "policy_cost_crore" in result
    assert "deadline" in result
    assert result["visualization"]["interventions"]
    assert result["timeline"]
    assert all(
        row["year"] == result["start_year"] + index
        for index, row in enumerate(result["timeline"])
    )
    assert all(
        {"baseline", "projected", "delta", "changed"} <= set(metric)
        for row in result["timeline"]
        for metric in row["indicators"].values()
    )


def test_integrated_flow_copilot_to_trade_off(client):
    """
    The whole user-facing flow through the API, exactly as the frontend
    drives it: Copilot -> Build Policy (internal scenario) -> Policy
    Designer "Generate policies" -> pick one -> Simulation -> Impact
    (target vs modeled) -> Trade-off analysis.
    """
    analyze = client.post(
        "/api/copilot/analyze",
        json={"message": (
            "I want to reduce deforestation from 500 hectares/year to 300 hectares/year using forest "
            "protection with 300 crore by 2035."
        )},
    ).json()
    requirement = analyze["structured_requirement"]
    assert requirement["goal"]["indicator"] == "forest_loss_ha"
    assert requirement["goal"]["baseline_value"] == 500
    assert requirement["goal"]["target_value"] == 300
    assert requirement["budget"]["value"] == 300
    assert requirement["deadline"] == 2035

    scenario = client.post("/api/scenarios/v2", json={"requirement": requirement}).json()
    gen = client.post(
        f"/api/scenarios/v2/{scenario['id']}/policies/generate-and-save",
        params={"num_candidates": 8},
    ).json()
    assert gen["supported"] is True

    policies = client.get(f"/api/policies/scenario/{scenario['id']}").json()
    assert len(policies) >= 6
    requested = next(p for p in policies if p["strategy"] == "user_requested")
    assert [p["rank"] for p in policies] == sorted(p["rank"] for p in policies)
    assert all(1 <= p["rank"] <= len(policies) for p in policies)
    assert requested["intervention_details"]
    assert all(
        detail["name"] and detail["explanation"]
        for detail in requested["intervention_details"]
    )
    assert requested["card"]["main_actions"]
    policy_id = requested["id"]

    sim = client.post(
        f"/api/policies/v2/{policy_id}/simulate", json={"start_year": 2025, "num_years": 10}
    ).json()
    assert len(sim["timeline"]) == 11

    impacts = client.get(f"/api/simulations/v2/{sim['simulation_run_id']}/impacts").json()
    target = impacts["target_impact"]
    # The user's target is compared against the MODELED result; it is
    # never assumed to be achieved.
    assert target["target"] == 300
    assert target["target_status"] in (
        "projected_target_achieved", "projected_target_not_achieved"
    )

    tradeoffs = client.get(f"/api/simulations/v2/{sim['simulation_run_id']}/tradeoffs").json()
    assert tradeoffs["trade_offs"]

    debate = client.post(f"/api/agents/v2/{policy_id}/analyze")
    # Debate requires the configured local model and never returns a fake result.
    assert debate.status_code == 503
    assert debate.json()["detail"]["category"] in {"not_configured", "unavailable", "timeout", "model_missing"}


def test_unclear_request_cannot_build_a_policy(client):
    # "Namaste" has no climate domain: Copilot returns no domain, and the
    # backend refuses to create the internal scenario rather than invent one.
    analyze = client.post("/api/copilot/analyze", json={"message": "Namaste"}).json()
    assert analyze["structured_requirement"]["domain"] is None
    r = client.post("/api/scenarios/v2", json={"requirement": analyze["structured_requirement"]})
    assert r.status_code == 400


def test_removed_duplicate_endpoints_are_gone(client):
    # The Climate-Planner-only orchestration endpoints must not linger
    # as a second way of running the pipeline.
    assert client.post("/api/copilot/full-analysis", json={"message": "x"}).status_code == 404
    assert client.post("/api/copilot/plan", json={"message": "x"}).status_code == 404


def test_unsupported_intervention_via_api(client):
    # TEST 6.
    r = client.post(
        "/api/policies/v2/generate",
        json={"requirement": {
            "domain": "forestry",
            "unsupported_requests": ["quantum_teleportation"],
        }},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["supported"] is False
    assert "quantum_teleportation" in data["reason"]


def test_full_persistence_pipeline(client):
    """
    The complete save flow: create scenario -> generate candidates ->
    persist a chosen policy -> simulate + persist -> read back
    persisted impacts/tradeoffs -> run + persist agent analysis ->
    generate a report. Exercises Phase 12/13 end-to-end.
    """
    analyze = client.post(
        "/api/copilot/analyze",
        json={"message": "I want to reduce urban heat with 100 crore by 2032."},
    ).json()
    requirement = analyze["structured_requirement"]
    assert requirement["domain"] == "urban_heat"

    scenario = client.post("/api/scenarios/v2", json={"requirement": requirement}).json()
    scenario_id = scenario["id"]
    assert scenario["domain"] == "urban_heat"

    fetched = client.get(f"/api/scenarios/v2/{scenario_id}").json()
    assert fetched["id"] == scenario_id

    generated = client.post(f"/api/scenarios/v2/{scenario_id}/policies/generate").json()
    assert generated["supported"] is True
    assert len(generated["candidates"]) >= 1
    candidate = generated["candidates"][0]

    saved_policy = client.post(
        f"/api/scenarios/v2/{scenario_id}/policies", json={"candidate": candidate}
    ).json()
    policy_id = saved_policy["id"]
    assert len(saved_policy["allocations"]) == len(candidate["allocations"])

    listed = client.get(f"/api/policies/v2/scenario/{scenario_id}").json()
    assert any(p["id"] == policy_id for p in listed)

    sim = client.post(
        f"/api/policies/v2/{policy_id}/simulate", json={"start_year": 2025, "num_years": 7}
    ).json()
    simulation_run_id = sim["simulation_run_id"]
    assert len(sim["timeline"]) == 8

    city_impact = client.get(
        f"/api/digital-twin/{scenario['city_id']}/policy-impact",
        params={"policy_id": policy_id},
    )
    assert city_impact.status_code == 200
    impact_data = city_impact.json()
    assert impact_data["source"] == "simulation_v2"
    assert impact_data["timeline"][-1]["year"] == 2050
    assert impact_data["visualization"]["interventions"]
    assert impact_data["spatial_data_available"] is False

    timeline_readback = client.get(f"/api/simulations/v2/{simulation_run_id}/timeline").json()
    assert timeline_readback["timeline"] == sim["timeline"]

    impacts = client.get(f"/api/simulations/v2/{simulation_run_id}/impacts").json()
    assert "co_benefits" in impacts

    tradeoffs = client.get(f"/api/simulations/v2/{simulation_run_id}/tradeoffs").json()
    assert tradeoffs["trade_offs"]

    agent_result = client.post(f"/api/agents/v2/{policy_id}/analyze")
    assert agent_result.status_code == 503
    assert agent_result.json()["detail"]["category"] in {"not_configured", "unavailable", "timeout", "model_missing"}

    report = client.get(f"/api/policies/v2/{policy_id}/report").json()
    assert "# Policy Report" in report["markdown"]
    assert "Assumptions & Model Limitations" in report["markdown"]


def test_saved_v2_policy_connects_to_dynamic_3d_impact_feed(client):
    requirement = client.post(
        "/api/copilot/analyze",
        json={"message": "Increase renewable energy in Pune with 500 crore by 2035."},
    ).json()["structured_requirement"]
    scenario = client.post("/api/scenarios/v2", json={"requirement": requirement}).json()
    generated = client.post(f"/api/scenarios/v2/{scenario['id']}/policies/generate").json()
    assert generated["supported"]
    candidate = generated["candidates"][0]
    saved = client.post(
        f"/api/scenarios/v2/{scenario['id']}/policies", json={"candidate": candidate}
    ).json()

    response = client.get(
        f"/api/digital-twin/{scenario['city_id']}/policy-impact",
        params={"policy_id": saved["id"]},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["source"] == "simulation_v2"
    assert {item["id"] for item in result["visualization"]["interventions"]} == {
        allocation["intervention_id"] for allocation in candidate["allocations"]
    }
    assert result["timeline"][-1]["indicators"]


def test_report_requires_simulation_first(client):
    # A policy that hasn't been simulated yet should error clearly,
    # not silently return an empty/fabricated report.
    analyze = client.post(
        "/api/copilot/analyze", json={"message": "I want to improve water availability."}
    ).json()
    scenario = client.post(
        "/api/scenarios/v2", json={"requirement": analyze["structured_requirement"]}
    ).json()
    generated = client.post(f"/api/scenarios/v2/{scenario['id']}/policies/generate").json()
    saved = client.post(
        f"/api/scenarios/v2/{scenario['id']}/policies",
        json={"candidate": generated["candidates"][0]},
    ).json()

    r = client.get(f"/api/policies/v2/{saved['id']}/report")
    assert r.status_code == 400


def test_integrated_flow_generate_and_save_readable_via_legacy_endpoint(client):
    """
    The integration-specific flow: Copilot -> Build Policy (create
    scenario) -> Policy Designer's "Generate policies" button
    (generate-and-save) -> the EXISTING, unmodified legacy
    GET /api/policies/scenario/{id} the Policy Designer/Comparison/
    Debate pages already use. Confirms the legacy-compatibility
    bridge (app/persistence_v2.py:compute_legacy_bridge_fields) makes
    every v2-generated policy fully readable through the old schema,
    and that "generate" replaces rather than accumulates on repeat.
    """
    analyze = client.post(
        "/api/copilot/analyze",
        json={"message": "I want to reduce CO2 emissions by 30% in Pune with a budget of 500 crore by 2035."},
    ).json()
    requirement = analyze["structured_requirement"]
    assert requirement["domain"] == "carbon_emissions"

    scenario = client.post("/api/scenarios/v2", json={"requirement": requirement}).json()
    scenario_id = scenario["id"]

    gen1 = client.post(
        f"/api/scenarios/v2/{scenario_id}/policies/generate-and-save",
        params={"num_candidates": 8},
    ).json()
    assert gen1["supported"] is True
    assert gen1["count"] >= 1

    legacy = client.get(f"/api/policies/scenario/{scenario_id}").json()
    assert len(legacy) == gen1["count"]
    for p in legacy:
        # Every legacy field the pre-existing Policy Designer/Comparison
        # pages read is populated, not left at the model's zero-default.
        assert p["source"] == "v2"
        assert p["strategy"] is not None
        assert isinstance(p["cost_crore"], (int, float))
        assert isinstance(p["interventions"], dict)
        assert p["rank"] >= 1

    # No duplicate strategies (spec item 8 — dedup by normalized
    # intervention combination, already enforced in policy_engine_v2,
    # verified here end-to-end through persistence).
    strategies = [p["strategy"] for p in legacy]
    assert len(strategies) == len(set(strategies))

    # Re-generating replaces rather than accumulates.
    gen2 = client.post(
        f"/api/scenarios/v2/{scenario_id}/policies/generate-and-save",
        params={"num_candidates": 8},
    ).json()
    legacy_after = client.get(f"/api/policies/scenario/{scenario_id}").json()
    assert len(legacy_after) == gen2["count"]


def test_unsupported_domain_never_fabricates_policies(client):
    # spec item 19: never fabricate policy alternatives.
    r = client.post(
        "/api/policies/v2/generate",
        json={"requirement": {"domain": "forestry", "unsupported_requests": ["nonsense_thing"]}},
    )
    data = r.json()
    assert data["supported"] is False
    assert "candidates" not in data or not data.get("candidates")


def test_dashboard_does_not_expose_future_simulation_results(client):
    cities = client.get("/api/cities").json()
    scenario = client.post("/api/scenarios", json={
        "city_id": cities[0]["id"],
        "name": "Dashboard Forecast Removal",
        "budget_crore": 500,
        "start_year": 2026,
        "end_year": 2040,
        "interventions": {},
        "constraints": [],
    }).json()

    client.post("/api/simulation/run", json={"scenario_id": scenario["id"]})
    dashboard = client.get(f"/api/dashboard/{scenario['id']}").json()

    assert "scenario" in dashboard
    assert "policies" in dashboard
    assert "weather" not in dashboard
    assert "timeline" not in dashboard
    assert "kpi" not in dashboard
    assert "simulation_run_id" not in dashboard


# ---- Copilot conversation: context + asking for what's missing ----

def _say(client, message, context=None):
    return client.post(
        "/api/copilot/analyze", json={"message": message, "context": context}
    ).json()


def test_copilot_can_build_without_a_target(client):
    r = _say(client, "Reduce CO2 emissions.")
    assert r["structured_requirement"]["domain"] == "carbon_emissions"
    assert r["ready_to_build"] is True
    assert r["needs_clarification"] is False
    text = " ".join(r["missing_information"])
    assert "target" not in text and "budget" in text and "deadline" in text
    assert "Build Policy" in r["reply"]


def test_each_policy_gets_a_cached_ollama_implementation_plan(client, monkeypatch):
    prompts = []

    def fake_ollama(prompt, temperature, num_predict=None):
        prompts.append(prompt)
        assert num_predict == 1000
        return {
            "explanation": {
                "policy_objective": "Improve waste recovery through a city recycling programme.",
                "how_it_works": "Separate and collect materials so they can be sorted and processed.",
                "expected_outcome": "Measure recovered material and landfill diversion against local records.",
            },
            "phases": [
                {
                    "phase": index,
                    "activities": [
                        "Review the selected waste stream with local teams",
                        "Match facility requirements to the policy capacity",
                        "Confirm operating handoffs before work begins",
                    ],
                    "milestones": ["Local team has reviewed the proposed work"],
                    "local_verification": ["Confirm locations and operating needs locally"],
                }
                for index in range(1, 6)
            ]
        }

    monkeypatch.setattr("app.ollama_client.call_ollama_json", fake_ollama)
    requirement = {
        "intent_type": "climate_planning",
        "domain": "waste_management",
        "goal": {
            "action": "reduce",
            "indicator": "waste_tonnes",
            "target_value": 25,
            "target_unit": "percent",
        },
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
        "deadline": 2035,
        "requested_interventions": ["recycling"],
        "unsupported_requests": [],
        "constraints": [],
        "location": "Pune",
        "missing_information": [],
    }
    scenario = client.post("/api/scenarios/v2", json={"requirement": requirement}).json()
    generated = client.post(
        f"/api/scenarios/v2/{scenario['id']}/policies/generate-and-save"
    ).json()
    assert generated["supported"] is True
    policies = client.get(f"/api/policies/scenario/{scenario['id']}").json()
    assert len(policies) >= 2
    recycling_policy = next(
        policy for policy in policies if "recycling" in policy["interventions_v2"]
    )
    recycling_detail = next(
        detail for detail in recycling_policy["intervention_details"]
        if detail["name"] == "Recycling Capacity"
    )
    assert "recovery" in recycling_detail["explanation"].lower()

    first = client.get(f"/api/policies/v2/{policies[0]['id']}/detail").json()
    assert first["implementation_plan"]["generated_by"]["ollama_plan"] is True
    assert len(first["implementation_plan"]["implementation_phases"]) == 5
    assert first["implementation_plan"]["implementation_phases"][0]["activities"][0].startswith("Review")
    assert "Pune" in prompts[0]
    assert str(policies[0]["id"]) in prompts[0]

    # A cached plan is reused for this policy; another policy receives its own context.
    cached = client.get(f"/api/policies/v2/{policies[0]['id']}/detail").json()
    assert cached["implementation_plan"]["generated_by"]["ollama_plan"] is True
    assert len(prompts) == 1
    client.get(f"/api/policies/v2/{policies[1]['id']}/detail")
    assert len(prompts) == 2
    assert str(policies[1]["id"]) in prompts[1]
    assert prompts[0] != prompts[1]


def test_implementation_details_cover_waste_energy_and_transport_policies(client):
    examples = [
        ("waste_management", "waste_segregation", "waste_tonnes", "decrease", 30, 147000),
        ("renewable_energy", "solar_expansion", "renewable_pct", "increase", 20, 21.6),
        ("sustainable_transport", "public_transport", "transport_emissions", "decrease", 15, 5.44),
    ]
    for domain, intervention, indicator, direction, target_pct, target_level in examples:
        requirement = {
            "intent_type": "climate_planning",
            "domain": domain,
            "goal": {
                "action": "increase" if direction == "increase" else "reduce",
                "indicator": indicator,
                "target_value": target_pct,
                "target_unit": "percent",
                "target_direction": direction,
            },
            "budget": {"value": 200, "currency": "INR", "unit": "crore"},
            "deadline": date.today().year + 4,
            "requested_interventions": [intervention],
            "unsupported_requests": [],
            "constraints": [],
            "location": "Pune",
            "missing_information": [],
        }
        scenario = client.post("/api/scenarios/v2", json={"requirement": requirement}).json()
        generated = client.post(
            f"/api/scenarios/v2/{scenario['id']}/policies/generate-and-save"
        ).json()
        assert generated["supported"] is True
        policies = client.get(f"/api/policies/scenario/{scenario['id']}").json()
        selected = next(
            policy for policy in policies if intervention in policy["interventions_v2"]
        )

        detail = client.get(f"/api/policies/v2/{selected['id']}/detail").json()
        plan = detail["implementation_plan"]
        primary = next(kpi for kpi in detail["kpis"] if kpi["is_primary"])

        assert len(plan["implementation_phases"]) == 5
        assert "estimate" in plan["timeline_assessment"]
        assert plan["implementation_context"]["city_or_region"] == "Pune"
        assert primary["target"] == target_level
        assert primary["projected"] is not None
        assert "not a verified forecast" in primary["projection_basis"]


def test_copilot_follow_up_completes_the_requirement(client):
    first = _say(client, "Reduce CO2 emissions.")
    second = _say(client, "20 million tonnes/year with 500 crore by 2035", first["structured_requirement"])
    req = second["structured_requirement"]
    assert req["domain"] == "carbon_emissions"
    assert req["goal"]["target_value"] == 20
    assert req["budget"]["value"] == 500
    assert req["deadline"] == 2035
    assert second["ready_to_build"] is True
    assert second["missing_information"] == []
    assert "Build Policy" in second["reply"]


def test_budget_only_api_generates_ranked_options(client):
    answer = _say(client, "Reduce unmanaged waste with a budget of 200 crore.")
    req = answer["structured_requirement"]
    assert answer["ready_to_build"] is True
    assert answer["target"] is None
    scenario = client.post("/api/scenarios/v2", json={"requirement": req}).json()
    result = client.post(
        f"/api/scenarios/v2/{scenario['id']}/policies/generate",
        params={"num_candidates": 4},
    ).json()
    assert result["supported"] is True
    assert result["candidates"]
    assert all(c["ranking"]["ranking_mode"] == "budget_only" for c in result["candidates"])


def test_user_can_switch_pending_target_to_budget_only(client):
    first = _say(client, "Increase renewable energy generation to 800 GWh/year with 200 crore.")
    assert first["ready_to_build"] is False
    second = _say(client, "I don't know the baseline, use budget only.", first["structured_requirement"])
    assert second["ready_to_build"] is True
    assert second["structured_requirement"]["goal"]["target_value"] is None
    assert second["structured_requirement"]["policy_mode"] == "budget_only"
    assert second["structured_requirement"]["budget"]["value"] == 200


def test_absolute_target_api_simulation_starts_from_user_baseline(client):
    answer = _say(
        client,
        "Reduce unmanaged waste in Pune from 210,000 tonnes/year to 150,000 tonnes/year with 200 crore.",
    )
    req = answer["structured_requirement"]
    assert answer["ready_to_build"] is True
    scenario = client.post("/api/scenarios/v2", json={"requirement": req}).json()
    generated = client.post(
        f"/api/scenarios/v2/{scenario['id']}/policies/generate-and-save",
        params={"num_candidates": 3},
    ).json()
    policy = client.get(f"/api/policies/scenario/{scenario['id']}").json()[0]
    run = client.post(
        f"/api/policies/v2/{policy['id']}/simulate",
        json={"start_year": 2025, "num_years": 5},
    ).json()
    impacts = client.get(f"/api/simulations/v2/{run['simulation_run_id']}/impacts").json()
    target = impacts["target_impact"]
    assert target["baseline"] == 210000
    assert target["target"] == 150000
    assert target["projected"] is not None
    assert target["target_unit_label"] == "tonnes/year"


def test_copilot_does_not_require_a_target_after_follow_up(client):
    first = _say(client, "I want to reduce urban heat")
    second = _say(client, "500 crore", first["structured_requirement"])
    assert second["structured_requirement"]["budget"]["value"] == 500
    remaining = " ".join(second["missing_information"])
    assert "budget" not in remaining
    assert "target" not in remaining
    assert second["ready_to_build"] is True


def test_copilot_deadline_alone_is_not_required_to_build(client):
    r = _say(client, "Reduce CO2 emissions by 30% with 500 crore")
    assert r["ready_to_build"] is True
    assert any("deadline" in m for m in r["missing_information"])  # asked, not required


def test_copilot_greeting_guides_instead_of_building(client):
    r = _say(client, "Namaste")
    assert r["intent"] == "casual"
    assert r["needs_clarification"] is False
    assert r["ready_to_build"] is False
    assert r["structured_requirement"]["domain"] is None
    assert "Hi!" in r["reply"]


def test_copilot_answers_hi_without_opening_a_policy_request(client):
    r = _say(client, "Hi")
    assert r["intent"] == "casual"
    assert r["structured_requirement"]["domain"] is None
    assert r["ready_to_build"] is False
    assert "Hi!" in r["reply"]


def test_generic_climate_planning_label_asks_for_a_goal(client):
    r = _say(client, "Climate Planning")
    assert r["structured_requirement"]["domain"] is None
    assert r["ready_to_build"] is False
    assert r["suggested_interventions"] == {}
    assert "climate goal" in r["reply"]


def test_general_climate_question_does_not_create_a_policy(client):
    r = _say(client, "What is urban heat?")
    assert r["intent"] == "general_question"
    assert r["structured_requirement"] is None
    assert r["ready_to_build"] is False


def test_general_question_does_not_inherit_pending_policy(client):
    first = _say(client, "Reduce CO2 emissions")
    question = _say(client, "What is climate change?", first["structured_requirement"])
    assert question["intent"] == "general_question"
    assert question["structured_requirement"] is None
    assert question["ready_to_build"] is False


def test_short_answers_and_corrections_update_pending_request(client):
    first = _say(client, "Reduce CO2 emissions")
    second = _say(client, "₹200 crore", first["structured_requirement"])
    assert second["structured_requirement"]["budget"]["value"] == 200
    third = _say(client, "Actually make it 35% by 2040", second["structured_requirement"])
    req = third["structured_requirement"]
    assert req["goal"]["target_value"] == 35
    assert req["budget"]["value"] == 200
    assert req["deadline"] == 2040


def test_separate_contexts_do_not_share_requirement_details(client):
    first = _say(client, "Reduce CO2 emissions")
    other = _say(client, "Improve water availability")
    follow_up = _say(client, "2040", other["structured_requirement"])
    assert follow_up["structured_requirement"]["domain"] == "water_security"
    assert follow_up["structured_requirement"]["deadline"] == 2040
    assert follow_up["structured_requirement"]["budget"] is None
    assert first["structured_requirement"]["budget"] is None


def test_copilot_domain_switch_resets_named_interventions(client):
    first = _say(client, "Reduce CO2 emissions using solar and EV by 30% with 400 crore by 2032")
    assert set(first["structured_requirement"]["requested_interventions"]) == {
        "solar_expansion", "ev_adoption"
    }
    second = _say(client, "actually I care more about water availability", first["structured_requirement"])
    req = second["structured_requirement"]
    assert req["domain"] == "water_security"
    assert req["goal"]["target_value"] is None  # target belonged to the old topic
    assert req["requested_interventions"] == []       # not carried across topics
    assert req["budget"]["value"] == 400              # stated facts persist
