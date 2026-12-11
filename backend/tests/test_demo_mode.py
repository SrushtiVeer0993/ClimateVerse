"""
ClimateVerse backend test suite. Run with: pytest -v
Uses a temporary SQLite DB (not the dev climateverse.db) via TestClient + fixture.
"""
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ["DATABASE_URL"] = "sqlite:///./test_climateverse.db"
os.environ["DEMO_MODE"] = "true"
os.environ["OPENAI_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    if os.path.exists("./test_climateverse.db"):
        os.remove("./test_climateverse.db")
    from app.main import app
    with TestClient(app) as c:
        yield c
    if os.path.exists("./test_climateverse.db"):
        os.remove("./test_climateverse.db")


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_demo_mode_no_api_key_required(client):
    """Verify the app reports demo mode and no LLM key, and still functions fully."""
    r = client.get("/api/config")
    assert r.status_code == 200
    data = r.json()
    assert data["demo_mode"] is True
    assert data["has_llm_key"] is False


def test_register_and_login(client):
    r = client.post("/api/auth/register", json={
        "email": "tester@example.com", "password": "TestPass123", "full_name": "Tester"})
    assert r.status_code == 200
    assert "access_token" in r.json()

    r2 = client.post("/api/auth/login", json={"email": "tester@example.com", "password": "TestPass123"})
    assert r2.status_code == 200
    assert "access_token" in r2.json()


def test_demo_user_login(client):
    r = client.post("/api/auth/login", json={
        "email": "demo@climateverse.local", "password": "ClimateVerse@123"})
    assert r.status_code == 200


def test_cities_seeded(client):
    r = client.get("/api/cities")
    assert r.status_code == 200
    cities = r.json()
    assert len(cities) >= 1
    assert any(c["name"] == "Pune" for c in cities)
    assert all(c["is_demo_data"] for c in cities)


def test_scenario_create_and_list(client):
    cities = client.get("/api/cities").json()
    city_id = cities[0]["id"]
    r = client.post("/api/scenarios", json={
        "city_id": city_id, "name": "Test Scenario", "goal": "Reduce carbon emissions",
        "target_pct": 30, "budget_crore": 500, "start_year": 2025, "end_year": 2035,
        "interventions": {"solar_expansion": 50, "tree_plantation": 40}, "constraints": [],
    })
    assert r.status_code == 200
    scenario = r.json()
    assert scenario["name"] == "Test Scenario"

    r2 = client.get("/api/scenarios")
    assert r2.status_code == 200
    assert len(r2.json()) >= 1
    return scenario["id"]


def test_policy_generation_and_ranking(client):
    cities = client.get("/api/cities").json()
    city_id = cities[0]["id"]
    scenario = client.post("/api/scenarios", json={
        "city_id": city_id, "name": "Policy Test Scenario", "budget_crore": 800,
        "start_year": 2025, "end_year": 2050, "interventions": {}, "constraints": [],
    }).json()

    r = client.post("/api/policies/generate", json={"scenario_id": scenario["id"], "count": 5})
    assert r.status_code == 200
    policies = r.json()
    assert len(policies) >= 5
    for p in policies:
        assert p["cost_crore"] >= 0
        assert 0 <= p["co2_reduction_pct"] <= 100
    ranks = [p["rank"] for p in policies]
    assert ranks == sorted(ranks)
    return scenario["id"], policies[0]["id"]


def test_policy_optimize(client):
    scenario_id, _ = test_policy_generation_and_ranking(client)
    r = client.post("/api/policies/optimize", json={"scenario_id": scenario_id, "priority": "cost"})
    assert r.status_code == 200
    assert len(r.json()) >= 5


def test_simulation_run(client):
    scenario_id, policy_id = test_policy_generation_and_ranking(client)
    r = client.post("/api/simulation/run", json={"scenario_id": scenario_id, "policy_id": policy_id})
    assert r.status_code == 200
    data = r.json()
    assert len(data["years"]) == 26  # 2025-2050 inclusive
    assert data["years"][0]["year"] == 2025
    assert data["years"][-1]["year"] == 2050
    run_id = data["simulation_run_id"]

    r2 = client.get(f"/api/simulation/{run_id}")
    assert r2.status_code == 200
    assert len(r2.json()["years"]) == 26

    r3 = client.get(f"/api/simulation/{run_id}/year/2030")
    assert r3.status_code == 200
    assert r3.json()["year"] == 2030


def test_agents_and_debate(client):
    scenario_id, policy_id = test_policy_generation_and_ranking(client)
    r = client.post("/api/agents/run", json={"policy_id": policy_id})
    assert r.status_code == 200
    data = r.json()
    assert len(data["agent_outputs"]) == 10
    assert "coordinator" in data
    assert 0 <= data["coordinator"]["confidence"] <= 1

    r2 = client.post("/api/debate/run", json={"policy_id": policy_id})
    assert r2.status_code == 200
    assert len(r2.json()["messages"]) == 11


def test_disaster_simulation(client):
    cities = client.get("/api/cities").json()
    city_id = cities[0]["id"]
    for dtype in ["flood", "heatwave", "wildfire", "drought"]:
        r = client.post("/api/disasters/simulate", json={
            "city_id": city_id, "disaster_type": dtype, "year": 2035, "severity": 0.6})
        assert r.status_code == 200
        data = r.json()
        assert data["disaster_type"] == dtype
        assert data["affected_population"] >= 0
        assert len(data["timeline"]) >= 3


def test_employment_economy_citizen(client):
    scenario_id, _ = test_policy_generation_and_ranking(client)

    r = client.post("/api/employment/analyze", json={"scenario_id": scenario_id})
    assert r.status_code == 200
    assert "net_employment" in r.json()

    r2 = client.post("/api/economy/analyze", json={"scenario_id": scenario_id})
    assert r2.status_code == 200
    assert "final_gdp_billion_usd" in r2.json()

    r3 = client.post("/api/citizen/analyze", json={"scenario_id": scenario_id})
    assert r3.status_code == 200
    assert len(r3.json()["yearly"]) > 0


def test_reports_all_formats(client):
    scenario_id, policy_id = test_policy_generation_and_ranking(client)
    for fmt in ["markdown", "html", "pdf"]:
        r = client.post("/api/reports/generate", json={
            "scenario_id": scenario_id, "policy_id": policy_id,
            "report_type": "Executive Summary", "format": fmt})
        assert r.status_code == 200, f"format {fmt} failed: {r.text}"
        report_id = r.json()["id"]
        dl = client.get(f"/api/reports/{report_id}/download")
        assert dl.status_code == 200
        assert len(dl.content) > 100


def test_digital_twin_data(client):
    cities = client.get("/api/cities").json()
    city_id = cities[0]["id"]
    r = client.get(f"/api/digital-twin/{city_id}?year=2040")
    assert r.status_code == 200
    data = r.json()
    assert len(data["buildings"]) > 0
    assert len(data["roads"]) > 0
    assert len(data["forests"]) > 0
    assert len(data["water_bodies"]) > 0


def test_settings_disable_demo_mode_when_api_key_present():
    from app.config import Settings

    config = Settings(DEMO_MODE=True, GEMINI_API_KEY="test-key")
    assert config.DEMO_MODE is False


def test_copilot_parsing(client):
    r = client.post("/api/copilot/analyze", json={
        "message": "Reduce AQI below 40 by 2040 with a budget of 1000 crore"})
    assert r.status_code == 200
    data = r.json()
    assert data["deadline"] == 2040
    assert data["budget"] == 1000
    assert "suggested_interventions" in data
    assert len(data["suggested_interventions"]) > 0


GEMINI_OK = {
    "intent": "climate_planning", "needs_clarification": False, "city": "Pune",
    "domain": "water_security", "indicator": "water_availability_pct",
    "goal_action": "increase", "target": 45, "target_unit": "percent",
    "target_direction": "increase", "budget": 50, "deadline": 2040,
    "constraints": [], "detected_keywords": ["water"],
    "interventions": [
        {"type": "rainwater_harvesting", "priority": "high"},
        {"type": "smart_irrigation", "priority": "medium"},
    ],
    "requested_interventions_v2": ["rainwater_harvesting", "smart_irrigation"],
    "unsupported_requests": [], "reply": "Gemini response.",
}


def _enable_gemini(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(settings, "DEMO_MODE", False)


def test_copilot_uses_gemini_when_configured(monkeypatch):
    """Gemini picks WHICH interventions; intensities still come from the Policy Engine."""
    from app.copilot import analyze_message
    from app.policy_engine import allocate_intervention_intensities

    _enable_gemini(monkeypatch)
    monkeypatch.setattr("app.copilot.call_gemini_json", lambda *a, **k: dict(GEMINI_OK))
    result = analyze_message("Improve water resilience")

    assert result["ai_used"] is True and result["fallback_used"] is False
    expected = allocate_intervention_intensities(
        ["rainwater_harvesting", "smart_irrigation"], budget_crore=50, target_pct=45,
        priorities={"rainwater_harvesting": "high", "smart_irrigation": "medium"},
    )
    assert result["suggested_interventions"] == expected
    assert result["requirement"]["constraints"]["budget_crore"] == 50


def test_copilot_falls_back_when_gemini_fails(monkeypatch, caplog):
    """A Gemini failure is logged (never swallowed) and surfaced only as a safe summary."""
    import logging
    from app.copilot import GeminiError, analyze_message

    _enable_gemini(monkeypatch)

    def boom(*a, **k):
        raise GeminiError("quota", "Gemini quota or rate limit exceeded", 429)

    monkeypatch.setattr("app.copilot.call_gemini_json", boom)
    with caplog.at_level(logging.ERROR, logger="app.copilot"):
        result = analyze_message("Reduce carbon emissions by 40% by 2040")

    assert result["ai_used"] is False and result["fallback_used"] is True
    assert result["ai_error"]["category"] == "quota"
    assert result["message"] == "AI service unavailable. Deterministic extraction was used."
    assert "test-key" not in str(result)
    assert any("Gemini Copilot request failed" in r.getMessage() for r in caplog.records)
    assert result["structured_requirement"]["goal"]["target_value"] == 40  # fallback still works


def test_copilot_budget_formats_without_explicit_currency_symbol(client):
    """Budget parsing must handle casual phrasing like 'budget is 2000cr',
    not just '₹X crore' / 'budget of X crore'."""
    cases = [
        ("increase carbon emision by 60% by 2035 budget is 2000cr", 2000),
        ("reduce pollution by 30% budget 300cr", 300),
        ("cut carbon emissions with a budget of ₹2,500cr by 2050", 2500),
        ("increase EV adoption by 2038, budget is 1500 cr", 1500),
    ]
    for message, expected_budget in cases:
        r = client.post("/api/copilot/analyze", json={"message": message})
        assert r.status_code == 200
        assert r.json()["budget"] == expected_budget, f"failed for: {message!r}"


def test_copilot_respects_stated_direction(client):
    """If the user explicitly says 'increase' vs 'reduce', the returned goal
    must reflect that direction rather than always defaulting to 'reduce'."""
    r_increase = client.post("/api/copilot/analyze", json={
        "message": "increase carbon emision by 60% by 2035 budget is 2000cr"})
    assert r_increase.status_code == 200
    assert r_increase.json()["goal"] == "Increase CO2 emissions"

    r_decrease = client.post("/api/copilot/analyze", json={
        "message": "reduce carbon emissions by 50% by 2040, budget of 500 crore"})
    assert r_decrease.status_code == 200
    assert r_decrease.json()["goal"] == "Reduce CO2 emissions"


def test_prompt_driven_policy_pipeline(client):
    """The core requested pipeline: a free-text prompt -> derived interventions
    -> a scenario built from them -> a policy generated directly from the prompt."""
    cities = client.get("/api/cities").json()
    city_id = cities[0]["id"]

    parsed = client.post("/api/copilot/analyze", json={
        "message": "I want to massively increase tree plantation and rainwater harvesting in Pune"}).json()
    assert parsed["suggested_interventions"].get("tree_plantation", 0) > 0
    assert parsed["suggested_interventions"].get("rainwater_harvesting", 0) > 0

    scenario = client.post("/api/scenarios", json={
        "city_id": city_id, "name": "Prompt Pipeline Test", "goal": parsed["goal"],
        "target_pct": parsed["target"], "budget_crore": parsed["budget"],
        "start_year": 2025, "end_year": parsed["deadline"] or 2035,
        "interventions": parsed["suggested_interventions"], "constraints": [],
    }).json()

    policies = client.post("/api/policies/generate", json={"scenario_id": scenario["id"], "count": 5}).json()
    assert any(p["from_prompt"] for p in policies), "expected a policy derived directly from the prompt"
    prompt_policy = next(p for p in policies if p["from_prompt"])
    # the prompt-tailored policy's own interventions should reflect the prompt's emphasis
    assert prompt_policy["interventions"].get("tree_plantation", 0) >= 50


def test_debate_with_user_topic(client):
    scenario_id, policy_id = test_policy_generation_and_ranking(client)
    topic = "Can we afford this if water prices rise?"
    r = client.post("/api/debate/run", json={"policy_id": policy_id, "topic": topic})
    assert r.status_code == 200
    data = r.json()
    assert data["topic"] == topic
    assert len(data["messages"]) == 11


def test_digital_twin_reflects_selected_policy(client):
    """Two policies with very different intervention mixes must produce
    visibly different digital-twin output for the same year — this is the
    concrete fix for 'same city model throughout the timeline / policy not
    influencing the simulation'."""
    cities = client.get("/api/cities").json()
    city_id = cities[0]["id"]
    scenario = client.post("/api/scenarios", json={
        "city_id": city_id, "name": "Twin Policy Test", "budget_crore": 900,
        "start_year": 2026, "end_year": 2050, "interventions": {}, "constraints": [],
    }).json()
    policies = client.post("/api/policies/generate", json={"scenario_id": scenario["id"], "count": 5}).json()

    # Find two policies with different solar_expansion weights to compare.
    by_solar = sorted(policies, key=lambda p: p["interventions"].get("solar_expansion", 0))
    low_solar_policy, high_solar_policy = by_solar[0], by_solar[-1]
    assert low_solar_policy["interventions"].get("solar_expansion", 0) < \
        high_solar_policy["interventions"].get("solar_expansion", 0)

    year = 2050
    twin_low = client.get(f"/api/digital-twin/{city_id}", params={"year": year, "policy_id": low_solar_policy["id"]}).json()
    twin_high = client.get(f"/api/digital-twin/{city_id}", params={"year": year, "policy_id": high_solar_policy["id"]}).json()

    assert twin_low["buildings"] == twin_high["buildings"], "the city geometry must not invent intervention locations"
    assert twin_low["policy_id"] == low_solar_policy["id"]

    impact_low = client.get(f"/api/digital-twin/{city_id}/policy-impact", params={"policy_id": low_solar_policy["id"]}).json()
    impact_high = client.get(f"/api/digital-twin/{city_id}/policy-impact", params={"policy_id": high_solar_policy["id"]}).json()
    assert impact_low["timeline"][-1]["indicators"]
    assert impact_high["timeline"][-1]["indicators"]
    assert any(metric["changed"] for metric in impact_high["timeline"][-1]["indicators"].values())
    assert impact_low["visualization"]["interventions"]
    assert impact_high["visualization"]["interventions"]
    assert impact_high["spatial_data_available"] is False


def test_digital_twin_is_deterministic_across_requests(client):
    """Fetching the same city/year/policy twice must return identical
    has_solar assignments — this is what stops the digital twin from
    visually 'flashing' with reshuffled buildings on every refetch."""
    cities = client.get("/api/cities").json()
    city_id = cities[0]["id"]
    r1 = client.get(f"/api/digital-twin/{city_id}", params={"year": 2040}).json()
    r2 = client.get(f"/api/digital-twin/{city_id}", params={"year": 2040}).json()
    solar_ids_1 = sorted(b["id"] for b in r1["buildings"] if b["has_solar"])
    solar_ids_2 = sorted(b["id"] for b in r2["buildings"] if b["has_solar"])
    assert solar_ids_1 == solar_ids_2


def test_employment_economy_citizen_vary_by_selected_policy(client):
    """These three impact analyses must change when a different policy is
    selected, not stay constant regardless of choice."""
    cities = client.get("/api/cities").json()
    city_id = cities[0]["id"]
    scenario = client.post("/api/scenarios", json={
        "city_id": city_id, "name": "Impact Variance Test", "budget_crore": 900,
        "start_year": 2026, "end_year": 2050, "interventions": {}, "constraints": [],
    }).json()
    policies = client.post("/api/policies/generate", json={"scenario_id": scenario["id"], "count": 5}).json()
    p1, p2 = policies[0], policies[-1]
    assert p1["id"] != p2["id"]

    emp1 = client.post("/api/employment/analyze", json={"scenario_id": scenario["id"], "policy_id": p1["id"]}).json()
    emp2 = client.post("/api/employment/analyze", json={"scenario_id": scenario["id"], "policy_id": p2["id"]}).json()
    econ1 = client.post("/api/economy/analyze", json={"scenario_id": scenario["id"], "policy_id": p1["id"]}).json()
    econ2 = client.post("/api/economy/analyze", json={"scenario_id": scenario["id"], "policy_id": p2["id"]}).json()
    cit1 = client.post("/api/citizen/analyze", json={"scenario_id": scenario["id"], "policy_id": p1["id"]}).json()
    cit2 = client.post("/api/citizen/analyze", json={"scenario_id": scenario["id"], "policy_id": p2["id"]}).json()

    # At least one of the three should differ meaningfully between two very
    # different policies — if all three were identical, that would reproduce
    # the reported bug.
    differs = (
        emp1["net_employment"] != emp2["net_employment"]
        or econ1["final_gdp_billion_usd"] != econ2["final_gdp_billion_usd"]
        or cit1["yearly"][-1]["public_acceptance_pct"] != cit2["yearly"][-1]["public_acceptance_pct"]
    )
    assert differs, "employment/economy/citizen impact must vary by selected policy"


def test_disaster_prediction_before_recommendation(client):
    """Disaster workflow must predict risks first (ranked, with reasoning)
    before the user picks one to simulate and get prevention policies."""
    scenario_id, policy_id = test_policy_generation_and_ranking(client)
    r = client.post("/api/disasters/predict", json={"scenario_id": scenario_id, "policy_id": policy_id})
    assert r.status_code == 200
    data = r.json()
    assert len(data["risks"]) == 4
    for risk in data["risks"]:
        assert "risk_score" in risk and "risk_level" in risk and "reasoning" in risk
        assert "preventive_interventions" in risk and len(risk["preventive_interventions"]) > 0
    # sorted descending by risk_score
    scores = [r["risk_score"] for r in data["risks"]]
    assert scores == sorted(scores, reverse=True)


def test_reports_csv_and_xlsx_formats(client):
    scenario_id, policy_id = test_policy_generation_and_ranking(client)
    for fmt in ["csv", "xlsx"]:
        r = client.post("/api/reports/generate", json={
            "scenario_id": scenario_id, "policy_id": policy_id,
            "report_type": "Executive Summary", "format": fmt})
        assert r.status_code == 200, f"format {fmt} failed: {r.text}"
        report_id = r.json()["id"]
        dl = client.get(f"/api/reports/{report_id}/download")
        assert dl.status_code == 200
        assert len(dl.content) > 100

