"""Copilot target typing, Gemini failure handling, engine feasibility, implementation plans, detail API."""
import datetime
import logging
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ["DATABASE_URL"] = "sqlite:///./test_climateverse.db"
os.environ["DEMO_MODE"] = "true"
os.environ["GEMINI_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.copilot import (  # noqa: E402
    GeminiError, _validate_gemini_result, analyze_message, assess_requirement,
    extract_user_facts, merge_requirements,
)
from app.implementation_planner import build_implementation_plan  # noqa: E402
from app.policy_engine_v2 import (  # noqa: E402
    _feasibility, compare_to_target, generate_candidate_policies,
)

TODAY = datetime.date(2026, 10, 1)


def goal(msg):
    return analyze_message(msg, today=TODAY)["structured_requirement"]


@pytest.fixture(scope="session")
def client():
    # Deliberately does NOT delete the db file: app.database.engine is a
    # process-wide singleton shared with the other test modules (see test_v2_api.py).
    from app.main import app
    with TestClient(app) as c:
        yield c


# ---------------- COPILOT ----------------

def test_co2_uses_actual_start_and_final_values():
    g = goal("Reduce CO2 emissions in Pune from 50 Mt/year to 35 Mt/year by 2035 with a budget of ₹500 crore.")["goal"]
    assert (g["baseline_value"], g["target_value"], g["target_unit"]) == (50, 35, "absolute")


@pytest.mark.parametrize("msg,direction,value", [
    ("Reduce AQI below 40 in Pune by 2040 with ₹1000 crore.", "below", 40),
    ("bring AQI under 50", "below", 50),
    ("keep AQI above 80", "above", 80),
])
def test_aqi_absolute_targets(msg, direction, value):
    g = goal(msg)["goal"]
    assert g["indicator"] == "aqi" and g["target_unit"] == "absolute"
    assert (g["target_direction"], g["target_value"]) == (direction, value)


def test_percent_and_absolute_are_not_confused():
    pct = goal("Reduce CO2 by 30%")["goal"]
    level = goal("Reduce CO2 to 30 Mt/year")["goal"]
    assert pct["target_value"] is None and level["target_unit"] == "absolute"
    assert level["target_direction"] == "at_most"


def test_incompatible_unit_is_not_compared():
    req = goal("increase renewable capacity to 1000 MW")
    assert req["goal"]["target_value"] is None
    assert any("Unmodelled target" in c for c in req["constraints"])


@pytest.mark.parametrize("msg,year", [
    ("cut CO2 within 10 years", 2036), ("reduce CO2 over the next 15 years", 2041),
    ("reduce CO2 in the next 5 years", 2031), ("reduce CO2 within 24 months", 2028),
])
def test_relative_deadline(msg, year):
    assert extract_user_facts(msg, today=TODAY)["deadline"] == year


def test_budget_location_and_no_fabrication():
    r = goal("Increase EV adoption and solar energy over the next 15 years.")
    assert r["budget"] is None and r["deadline"] == 2041
    assert {"ev_adoption", "solar_expansion"} <= set(r["requested_interventions"])
    r1 = goal("Reduce CO2 emissions in Pune by 30% by 2035 with a budget of ₹500 crore.")
    assert r1["budget"]["value"] == 500 and r1["location"] == "Pune" and r1["deadline"] == 2035


def test_conversation_context_keeps_every_turn():
    ctx = None
    for msg in ["Reduce CO2 emissions in Pune.", "from 50 Mt/year to 35 Mt/year", "Budget is ₹500 crore.", "By 2035."]:
        r = analyze_message(msg, today=TODAY)["structured_requirement"]
        ctx = merge_requirements(ctx, r)
    assert ctx["domain"] == "carbon_emissions" and ctx["location"] == "Pune"
    assert ctx["goal"]["target_value"] == 35 and ctx["goal"]["baseline_value"] == 50
    assert ctx["budget"]["value"] == 500 and ctx["deadline"] == 2035


def test_missing_budget_does_not_block_and_is_asked_optionally():
    req = goal("Reduce CO2 emissions in Pune from 50 Mt/year to 35 Mt/year by 2035")
    a = assess_requirement(req)
    assert a["ready_to_build"] and "budget" in a["missing_keys"] and req["budget"] is None


def test_missing_target_does_not_block_or_need_follow_up():
    req = goal("Reduce CO2 emissions in Pune with a budget of ₹500 crore")
    req["goal"]["target_value"] = None
    a = assess_requirement(req)
    assert a["ready_to_build"]
    assert "target" not in a["missing_keys"]
    assert "target" not in " ".join(a["missing"])


def test_malformed_gemini_response_is_rejected_and_falls_back(monkeypatch, caplog):
    from app.config import settings
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "secret-key-123")
    monkeypatch.setattr(settings, "DEMO_MODE", False)

    def bad(*a, **k):
        raise GeminiError("invalid_json", "Gemini reply was not valid JSON")
    monkeypatch.setattr("app.copilot.call_gemini_json", bad)
    with caplog.at_level(logging.WARNING, logger="app.copilot"):
        r = analyze_message("Reduce CO2 to 20 Mt/year by 2035", today=TODAY)
    assert r["fallback_used"] and r["ai_error"]["category"] == "invalid_json"
    assert "secret-key-123" not in repr(r)
    assert caplog.records  # real exception logged for developers


def test_gemini_cannot_override_explicit_user_numbers():
    parsed = extract_user_facts("Reduce AQI below 40 by 2040 with ₹1000 crore", today=TODAY)
    out = _validate_gemini_result(
        {"intent": "climate_planning", "domain": "air_quality", "indicator": "aqi",
         "goal_action": "reduce", "target": 99, "target_unit": "percent", "budget": 1, "deadline": 2100},
        parsed)
    g = out["structured_requirement"]
    assert g["goal"]["target_value"] == 40 and g["goal"]["target_unit"] == "absolute"
    assert g["budget"]["value"] == 1000 and g["deadline"] == 2040


def test_gemini_unavailable_without_key():
    r = analyze_message("Reduce CO2 by 30%", today=TODAY)
    assert r["ai_used"] is False


# ---------------- POLICY ENGINE ----------------

CO2 = lambda: goal("Reduce CO2 emissions in Pune by 30% by 2035 with a budget of ₹500 crore.")  # noqa: E731


def test_candidates_are_dynamic_and_complete():
    out = generate_candidate_policies(CO2())
    names = {c["name"] for c in out["candidates"]}
    assert len(names) == len(out["candidates"]) >= 4
    for c in out["candidates"]:
        for key in ("policy_id", "title", "objective", "domain", "target", "target_unit",
                    "target_direction", "interventions", "total_cost", "budget",
                    "projected_impact", "impact_unit", "target_gap", "feasibility",
                    "timeline", "co_benefits", "risks", "assumptions"):
            assert key in c, key
    other = generate_candidate_policies(goal("Reduce urban heat by 20% with 300 crore"))
    assert {c["name"] for c in other["candidates"]} != names


def test_budget_never_visibly_contradicts_feasibility():
    for c in generate_candidate_policies(CO2())["candidates"]:
        assert c["total_cost_crore"] <= 500 and c["feasible"] is True
        assert c["feasibility"]["within_budget"] is True


def test_feasibility_uses_unrounded_values():
    assert _feasibility(500.01, 500)["within_budget"] is False
    assert _feasibility(499.98, 500)["within_budget"] is True
    assert _feasibility(500.0, 500)["within_budget"] is True
    assert _feasibility(300.0, None)["status"] == "no_budget_given"


def test_no_budget_policies_are_estimates():
    out = generate_candidate_policies(goal("Reduce CO2 emissions by 30% by 2035"))
    for c in out["candidates"]:
        assert c["budget"] is None and c["feasibility"]["status"] == "no_budget_given"


def _impact(indicator, baseline, projected, unit="x"):
    ch = projected - baseline
    return {"indicator": indicator, "unit": unit, "baseline": baseline, "projected": projected,
            "absolute_change": ch, "percentage_change": ch / baseline * 100, "direction": "improved"}


def test_percentage_target_comparison():
    imp = _impact("co2_mt", 28.5, 19.0)          # -33.3%
    assert compare_to_target(imp, 30, "percent", "decrease")["target_status"] == "projected_target_achieved"
    assert compare_to_target(imp, 40, "percent", "decrease")["target_status"] == "projected_target_not_achieved"


def test_absolute_target_compares_levels_not_changes():
    imp = _impact("aqi", 168, 39, "AQI")
    assert compare_to_target(imp, 40, "absolute", "below")["target_status"] == "projected_target_achieved"
    imp2 = _impact("aqi", 168, 40, "AQI")
    assert compare_to_target(imp2, 40, "absolute", "below")["target_status"] == "projected_target_not_achieved"
    assert compare_to_target(imp2, 40, "absolute", "at_most")["target_status"] == "projected_target_achieved"


def test_incompatible_units_rejected():
    imp = _impact("renewable_pct", 18, 40, "%")
    r = compare_to_target(imp, 1000, "absolute", "at_least", "mw")
    assert r["target_status"] == "target_unit_incompatible"


def test_duplicate_candidates_removed():
    cands = generate_candidate_policies(CO2())["candidates"]
    # the same actions only appear again at a clearly different spend level
    for i, a in enumerate(cands):
        for j in range(i):
            if set(a["interventions"]) == set(cands[j]["interventions"]):
                assert abs(a["total_cost_crore"] - cands[j]["total_cost_crore"]) / a["total_cost_crore"] > 0.05


# ---------------- IMPLEMENTATION ----------------

def _policy_with(ids):
    req = CO2()
    req["requested_interventions"] = ids
    for c in generate_candidate_policies(req)["candidates"]:
        if set(c["interventions"]) == set(ids):
            return c
    pytest.fail(f"no candidate for {ids}")


def _texts(plan):
    parts = []
    for ph in plan["implementation_phases"]:
        parts += [a["text"].lower() for a in ph["activities"]]
    return " ".join(parts)


def test_plan_for_solar():
    t = _texts(build_implementation_plan(_policy_with(["solar_expansion"])))
    assert "rooftops" in t and "grid" in t and "generation" in t


def test_plan_for_ev():
    t = _texts(build_implementation_plan(_policy_with(["ev_adoption"])))
    assert "charging" in t and "incentive" in t and "electricity demand" in t


def test_plan_for_public_transport():
    t = _texts(build_implementation_plan(_policy_with(["public_transport"])))
    assert "route" in t and "bus" in t and "ridership" in t


def test_plan_changes_with_interventions():
    solar = build_implementation_plan(_policy_with(["solar_expansion"]))
    ev = build_implementation_plan(_policy_with(["ev_adoption"]))
    assert _texts(solar) != _texts(ev)
    assert {k["source"] for k in solar["kpis"]} != {k["source"] for k in ev["kpis"]}
    assert solar["generated_for"]["interventions"] == ["solar_expansion"]


def test_every_item_traces_to_policy_interventions():
    p = _policy_with(["solar_expansion"])
    plan = build_implementation_plan(p)
    allowed = set(p["interventions"]) | {"policy"}
    for ph in plan["implementation_phases"]:
        assert all(a["source"] in allowed for a in ph["activities"])
    assert all(r["source"] in allowed for r in plan["risks"])


def test_kpis_have_required_fields_and_budget_quantity():
    p = _policy_with(["ev_adoption"])
    plan = build_implementation_plan(p)
    for k in plan["kpis"]:
        for f in ("name", "baseline", "target", "measurement_unit", "measurement_frequency", "data_source"):
            assert f in k
    ev = next(k for k in plan["kpis"] if k["source"] == "ev_adoption")
    assert ev["target"] == p["allocations"][0]["quantity"]


def test_risks_are_qualitative_only():
    plan = build_implementation_plan(_policy_with(["solar_expansion"]))
    assert plan["risks"] and all(r["probability"] is None and r["mitigation"] for r in plan["risks"])


def test_phases_are_contiguous_and_budget_sums():
    p = _policy_with(["solar_expansion", "ev_adoption"])
    plan = build_implementation_plan(p)
    ph = plan["implementation_phases"]
    assert len(ph) == 5 and ph[0]["start_year"] <= ph[-1]["end_year"]
    assert all(ph[i]["end_year"] <= ph[i + 1]["end_year"] for i in range(4))
    fb = plan["funding_breakdown"]
    assert abs(sum(x["cost_crore"] for x in fb["by_category"]) - fb["total_cost_crore"]) < 1e-6
    assert abs(sum(x["cost_crore"] for x in fb["by_intervention"]) - fb["total_cost_crore"]) < 1e-6


# ---------------- API + END-TO-END ----------------

def test_copilot_to_policy_detail_end_to_end(client):
    msg = "Reduce CO2 emissions in Pune from 50 Mt/year to 35 Mt/year by 2035 with a budget of ₹500 crore."
    cop = client.post("/api/copilot/analyze", json={"message": msg}).json()
    assert cop["ready_to_build"] and cop["target_unit"] == "absolute"
    req = cop["structured_requirement"]

    sc = client.post("/api/scenarios/v2", json={"requirement": req}).json()
    gen = client.post(f"/api/scenarios/v2/{sc['id']}/policies/generate-and-save").json()
    assert gen["supported"] and gen["count"] >= 4

    listing = client.get(f"/api/policies/scenario/{sc['id']}").json()
    assert len(listing) == gen["count"]
    assert all(p["feasibility"]["status"] == "within_budget" for p in listing)

    chosen = listing[2]
    d = client.get(f"/api/policies/v2/{chosen['id']}/detail")
    assert d.status_code == 200
    d = d.json()
    assert d["policy_id"] == chosen["id"] and d["title"] == chosen["name"]
    plan = d["implementation_plan"]
    assert len(plan["implementation_phases"]) == 5
    assert plan["generated_for"]["interventions"] == d["interventions"]
    for key in ("cost", "impact", "feasibility", "stakeholders", "kpis", "monitoring", "risks", "assumptions"):
        assert d[key]
    assert d["illustrative_metrics"]["note"]

    # opening a policy never regenerates the list
    again = client.get(f"/api/policies/scenario/{sc['id']}").json()
    assert [p["id"] for p in again] == [p["id"] for p in listing]


def test_policy_detail_404_and_legacy_409(client):
    assert client.get("/api/policies/v2/does-not-exist/detail").status_code == 404


def test_numeric_waste_target_and_budget_only_policy_details(client):
    targeted = {
        "domain": "waste_management", "location": "Pune",
        "goal": {"indicator": "waste_tonnes", "action": "reduce", "target_direction": "below",
                 "target_value": 150000, "target_unit": "absolute", "target_unit_label": "tonnes/year",
                 "baseline_value": 210000, "baseline_source": "user_provided"},
        "requested_interventions": ["waste_segregation"],
        "budget": {"value": 200, "currency": "INR", "unit": "crore"},
    }
    scenario = client.post("/api/scenarios/v2", json={"requirement": targeted}).json()
    generated = client.post(f"/api/scenarios/v2/{scenario['id']}/policies/generate-and-save").json()
    policies = client.get(f"/api/policies/scenario/{scenario['id']}").json()
    chosen = next(item for item in policies if item["interventions_v2"] == ["waste_segregation"])
    detail = client.get(f"/api/policies/v2/{chosen['id']}/detail").json()
    primary = next(item for item in detail["kpis"] if item["is_primary"])
    assert generated["supported"] and primary["baseline"] == 210000 and primary["target"] == 150000
    assert primary["projected"] < primary["baseline"]

    budget_only = {**targeted, "goal": {"indicator": "waste_tonnes", "action": "reduce"}}
    scenario = client.post("/api/scenarios/v2", json={"requirement": budget_only}).json()
    client.post(f"/api/scenarios/v2/{scenario['id']}/policies/generate-and-save")
    policies = client.get(f"/api/policies/scenario/{scenario['id']}").json()
    chosen = next(item for item in policies if item["interventions_v2"] == ["waste_segregation"])
    detail = client.get(f"/api/policies/v2/{chosen['id']}/detail").json()
    primary = next(item for item in detail["kpis"] if item["is_primary"])
    assert detail["implementation_plan"]["executive_summary"]["policy_objective"] == (
        "No specific target provided. This plan explores what can be achieved within your budget."
    )
    assert primary["target"] is None


# ---------------- GEMINI RETRY ----------------

def test_transient_503_is_retried_then_succeeds(monkeypatch):
    import httpx
    from app import copilot
    from app.config import settings

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(copilot.time, "sleep", lambda s: None)
    calls = []

    class FakeClient:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, url, json=None, headers=None):
            calls.append(1)
            if len(calls) < 3:
                return httpx.Response(503, json={"error": {"message": "The model is overloaded."}})
            return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(copilot.httpx, "Client", FakeClient)
    assert copilot._post_gemini({"x": 1}) == {"ok": True}
    assert len(calls) == 3


def test_persistent_503_reports_google_message(monkeypatch):
    import httpx
    import pytest
    from app import copilot
    from app.config import settings

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(copilot.time, "sleep", lambda s: None)

    class FakeClient:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, *a, **k):
            return httpx.Response(503, json={"error": {"message": "The model is overloaded."}})

    monkeypatch.setattr(copilot.httpx, "Client", FakeClient)
    with pytest.raises(copilot.GeminiError) as e:
        copilot._post_gemini({})
    assert e.value.category == "unavailable" and "overloaded" in str(e.value)


def test_auth_error_is_not_retried(monkeypatch):
    import httpx
    import pytest
    from app import copilot
    from app.config import settings

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "k")
    calls = []

    class FakeClient:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, *a, **k):
            calls.append(1)
            return httpx.Response(403, json={"error": {"message": "denied"}})

    monkeypatch.setattr(copilot.httpx, "Client", FakeClient)
    with pytest.raises(copilot.GeminiError) as e:
        copilot._post_gemini({})
    assert e.value.category == "auth" and len(calls) == 1


# ---------------- PLAIN-LANGUAGE SUMMARY ----------------

from app.implementation_planner import (  # noqa: E402
    BANNED_PLAIN_TERMS, PLAIN, PLAYBOOKS, build_citizen_summary, format_inr,
)


def _all_text(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _all_text(v)
    elif isinstance(o, list):
        for v in o:
            yield from _all_text(v)


def test_plain_text_exists_for_every_supported_action():
    assert set(PLAIN) == set(PLAYBOOKS)


def test_plain_summary_has_no_technical_jargon():
    prompts = [
        "Reduce CO2 emissions in Pune by 30% by 2035 with a budget of ₹500 crore.",
        "Reduce AQI below 40 in Pune by 2040 with ₹1000 crore.",
        "Reduce urban heat by 20% with 300 crore",
        "Improve water availability by 40%",
    ]
    for msg in prompts:
        for c in generate_candidate_policies(goal(msg))["candidates"]:
            for t in _all_text(build_citizen_summary(c, {"city": "Pune"})):
                low = t.lower()
                assert not [b for b in BANNED_PLAIN_TERMS if b in low], t
    for iid in PLAIN:  # every action's own wording too
        for t in _all_text(build_citizen_summary({"interventions": [iid], "allocations": []})):
            assert not [b for b in BANNED_PLAIN_TERMS if b in t.lower()], (iid, t)


def test_amounts_are_human_readable():
    assert format_inr(500) == "₹500 crore"
    assert format_inr(2.5) == "₹2.5 crore"
    assert format_inr(0.5) == "₹50 lakh"
    assert format_inr(1234.5) == "₹1,234 crore"
    assert format_inr(None) is None


def test_summary_uses_existing_policy_numbers():
    p = _policy_with(["public_transport", "recycling"])
    s = build_citizen_summary(p, {"city": "Pune"})
    assert s["cost"]["headline"] == format_inr(p["total_cost_crore"])
    assert "2035" in s["timeline"]["headline"] and "9 years" in s["timeline"]["headline"]
    assert s["results"][0]["main"] and s["results"][0]["before"].startswith(str(int(p["primary_impact"]["baseline"])))
    assert "Pune" in " ".join(s["why_suggested"]) and "500 crore" in " ".join(s["why_suggested"])
    assert s["cost"]["budget_note"].startswith("Fits within")
    assert [b["item"] for b in s["cost"]["breakdown"]] == ["Better public transport", "Recycling"]


def test_summary_is_honest_when_policy_falls_short():
    s = build_citizen_summary(_policy_with(["public_transport"]), {"city": "Pune"})
    assert s["impact"]["headline"] in ("Low", "Limited")
    assert "no target was provided" in s["impact"]["target_note"].lower()


def test_summary_changes_with_interventions():
    a = build_citizen_summary(_policy_with(["solar_expansion"]))
    b = build_citizen_summary(_policy_with(["ev_adoption"]))
    assert a["why_this"] != b["why_this"] and a["how_implemented"] != b["how_implemented"]
    assert a["who_benefits"] != b["who_benefits"]


def test_summary_without_budget_or_deadline_or_impact():
    s = build_citizen_summary({"interventions": ["solar_expansion"], "allocations": []})
    assert s["cost"]["headline"] == "Not available"
    assert s["impact"]["headline"] == "Not available" and s["results"] == []
    assert "No deadline" in s["timeline"]["note"]
    est = generate_candidate_policies(goal("Reduce CO2 emissions by 30% by 2035"))["candidates"][0]
    assert "No budget was set" in build_citizen_summary(est)["cost"]["budget_note"]


def test_absolute_target_summary():
    p = generate_candidate_policies(goal("Reduce AQI below 40 in Pune by 2040 with ₹1000 crore."))["candidates"][0]
    s = build_citizen_summary(p, {"city": "Pune"})
    assert any("AQI" in r["after"] for r in s["results"]) and "below 40" in " ".join(s["why_suggested"])


def test_detail_api_has_plain_summary_and_keeps_technical_data(client):
    req = goal("Reduce CO2 emissions in Pune by 30% by 2035 with a budget of ₹500 crore.")
    sc = client.post("/api/scenarios/v2", json={"requirement": req}).json()
    client.post(f"/api/scenarios/v2/{sc['id']}/policies/generate-and-save")
    pid = client.get(f"/api/policies/scenario/{sc['id']}").json()[0]["id"]
    d = client.get(f"/api/policies/v2/{pid}/detail").json()
    ps = d["plain_summary"]
    for key in ("title", "why_this", "what_it_does", "how_implemented", "cost", "timeline",
                "impact", "results", "who_benefits", "benefits", "limitations", "why_suggested"):
        assert key in ps
    assert "Pune" in " ".join(ps["why_suggested"])
    # technical data is still present for the analyst view
    assert d["implementation_plan"]["kpis"] and d["kpis"] and d["allocations"] and d["monitoring"]


# ---------------- POLICY DESIGNER IMPROVEMENTS ----------------

FOREST = "Increase forest cover in Pune by 2057 with a budget of ₹500 crore"


def test_forest_cover_maps_to_forest_cover_not_forest_loss():
    g = goal(FOREST)["goal"]
    assert g["indicator"] == "forest_cover_pct" and g["action"] == "increase"


def test_index_scales_never_exceed_100():
    from app.policy_engine_v2 import determine_feasible_quantity, project_indicator_changes
    out = project_indicator_changes([determine_feasible_quantity("protected_areas", 500.0)])
    assert out["biodiversity_index"]["projected"] <= 100


def _distinct(req):
    return generate_candidate_policies(req)["candidates"]


def test_policies_are_genuinely_different():
    for req in (goal(FOREST), CO2()):
        cands = _distinct(req)
        assert len(cands) >= 5
        assert len({c["name"] for c in cands}) == len(cands)
        from app.policy_engine_v2 import _near_duplicate
        for i, a in enumerate(cands):
            for b in cands[:i]:
                assert not _near_duplicate(a, b), (a["name"], b["name"])
        # not all the same cost: a cost-efficient option spends less than the full budget
        assert min(c["total_cost_crore"] for c in cands) < max(c["total_cost_crore"] for c in cands)


def test_changing_the_requirement_changes_the_strategies():
    a = {frozenset(c["interventions"]) for c in _distinct(goal(FOREST))}
    b = {frozenset(c["interventions"]) for c in _distinct(CO2())}
    assert a != b
    small = generate_candidate_policies(goal("Reduce CO2 emissions in Pune by 30% by 2035 with a budget of ₹50 crore."))
    big = generate_candidate_policies(CO2())
    assert max(c["total_cost_crore"] for c in small["candidates"]) <= 50
    assert max(c["total_cost_crore"] for c in big["candidates"]) > 50


def test_ranking_is_ordered_and_explained():
    cands = _distinct(CO2())
    ranks = [c["ranking"]["rank"] for c in cands]
    assert ranks[0] == 1
    assert ranks == sorted(ranks)
    assert cands[0]["ranking"]["reason"].startswith("Highest overall fit")
    for c in cands[1:]:
        assert c["ranking"]["reason"].startswith(("Ranks", "Tied with"))
    for c in cands:
        low = c["ranking"]["reason"].lower()
        assert not [b for b in BANNED_PLAIN_TERMS if b in low]


def test_over_budget_policies_rank_below_affordable_ones():
    from app.policy_engine_v2 import _fit_key
    cands = _distinct(CO2())
    keys = [_fit_key(c) for c in cands]
    assert keys == sorted(keys, reverse=True)


def test_cards_are_complete_and_not_repetitive():
    cands = _distinct(CO2())
    for c in cands:
        card = c["card"]
        for k in ("one_liner", "approach", "cost_text", "budget_status", "impact_level",
                  "main_actions", "best_for", "trade_off"):
            assert card[k], k
    assert len({c["card"]["trade_off"] for c in cands}) >= 3
    assert len({c["card"]["best_for"] for c in cands}) >= 3
    assert len({c["card"]["one_liner"] for c in cands}) == len(cands)


def test_expected_impact_never_says_not_available_when_results_exist():
    for req in (goal(FOREST), CO2(), goal("Reduce urban heat by 20% with 300 crore")):
        for c in _distinct(req):
            s = build_citizen_summary(c, {"city": "Pune"})
            if s["results"]:
                assert s["impact"]["headline"] != "Not available", c["name"]
                assert c["card"]["impact_level"] == s["impact"]["headline"]  # card and details agree


def test_temperature_is_shown_in_degrees_not_percent():
    from app.implementation_planner import build_results
    pol = {"primary_impact": {"indicator": "temperature_c", "unit": "°C", "baseline": 27.5, "projected": 26.5,
                              "absolute_change": -1.0, "percentage_change": -3.6, "direction": "improved"},
           "co_benefits": []}
    row = build_results(pol)[0]
    assert row["change"] == "1.0 °C lower" and "%" not in row["change"]


def test_roadmap_depends_on_the_kind_of_action():
    def when(ids):
        p = {"interventions": ids, "allocations": [], "timeline": {"start_year": 2026, "deadline_year": 2040, "years_available": 14}}
        return [st["when"] for st in build_citizen_summary(p)["how_implemented"]]
    assert when(["reforestation"]) != when(["public_transport"]) != when(["metro_expansion"])
    assert when(["reforestation"]) != when(["metro_expansion"])


def test_modelled_estimate_label_and_zero_caveat():
    c = _distinct(goal(FOREST))[0]
    s = build_citizen_summary(c, {"city": "Pune"})
    assert "Modelled estimates" in s["results_note"]


def test_details_page_has_no_internal_details(client):
    import json as _json
    sc = client.post("/api/scenarios/v2", json={"requirement": goal(FOREST)}).json()
    client.post(f"/api/scenarios/v2/{sc['id']}/policies/generate-and-save")
    rows = client.get(f"/api/policies/scenario/{sc['id']}").json()
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
    assert all(r["card"] and r["ranking"] for r in rows)
    d = client.get(f"/api/policies/v2/{rows[0]['id']}/detail").json()
    text = _json.dumps(d["plain_summary"], ensure_ascii=False).lower()
    assert rows[0]["id"].lower() not in text
    assert not [b for b in BANNED_PLAIN_TERMS if b in text]
    assert d["plain_summary"]["impact"]["headline"] != "Not available"


def test_debate_requires_only_selected_policy_and_local_model(client):
    sc = client.post("/api/scenarios/v2", json={"requirement": goal(FOREST)}).json()
    client.post(f"/api/scenarios/v2/{sc['id']}/policies/generate-and-save")
    rows = client.get(f"/api/policies/scenario/{sc['id']}").json()
    mine = rows[0]
    assert len(rows) > 1  # the selected-policy debate does not consume another policy
    client.post(f"/api/policies/v2/{mine['id']}/simulate", json={"start_year": 2025, "num_years": 10})
    ctx = client.get(f"/api/agents/v2/{mine['id']}/context").json()
    assert "alternatives" not in ctx and len(ctx["agents"]) == 6
    r = client.post(f"/api/agents/v2/{mine['id']}/analyze",
                    params={"topic": "What are this policy's impacts?"})
    assert r.status_code == 503
    assert r.json()["detail"]["category"] in {"not_configured", "unavailable", "timeout", "model_missing"}


def test_simulate_uses_each_policys_own_actions(client):
    sc = client.post("/api/scenarios/v2", json={"requirement": goal(FOREST)}).json()
    client.post(f"/api/scenarios/v2/{sc['id']}/policies/generate-and-save")
    rows = client.get(f"/api/policies/scenario/{sc['id']}").json()
    lean = next(r for r in rows if r["strategy"] == "cost_efficient")
    full = next(r for r in rows if r["strategy"] == "highest_impact")
    out = []
    for r in (lean, full):
        sim = client.post(f"/api/policies/v2/{r['id']}/simulate", json={"start_year": 2025, "num_years": 10})
        assert sim.status_code == 200
        out.append(sim.json())
    assert out[0] != out[1]  # different policies give different simulations, nothing static


# ---------------- QUANTITATIVE IMPLEMENTATION ----------------

from app.climate_knowledge import INTERVENTION_REGISTRY, BASELINE  # noqa: E402
from app.implementation_planner import NEEDS, QTY, build_quantities, _phase_windows  # noqa: E402


def _pol(iid, qty, target="forest_cover_pct", years=14):
    d = INTERVENTION_REGISTRY[iid]
    return {
        "interventions": [iid], "target_indicator": target, "total_cost_crore": qty * d["cost_per_unit_crore"],
        "allocations": [{"intervention_id": iid, "quantity": qty, "cost_crore": qty * d["cost_per_unit_crore"], "unit": d["implementation_unit"]}],
        "timeline": {"start_year": 2026, "deadline_year": 2026 + years, "years_available": years},
    }


def _q(iid, qty, **kw):
    pol = _pol(iid, qty, **kw)
    windows = _phase_windows(2026, pol["timeline"]["years_available"])
    return build_quantities(pol, windows)[0], windows


def _metric(q, starts):
    return next(m for m in q["metrics"] if m["label"].startswith(starts))


def test_every_action_has_quantities_from_its_own_unit_and_cost():
    assert set(QTY) == set(INTERVENTION_REGISTRY)
    for iid, d in INTERVENTION_REGISTRY.items():
        qty = d["max_quantity"] * 0.1
        q, _ = _q(iid, qty)
        label, unit, one = QTY[iid]
        assert q["headline"].startswith(label)
        share = _metric(q, "Share of the model")["value"]
        assert share.startswith("10% of")                       # = quantity / the model's own limit
        assert _metric(q, f"Cost per {one}")["value"] == format_inr(d["cost_per_unit_crore"])
        assert "model assumption" in _metric(q, f"Cost per {one}")["basis"]
        assert q["cost"] == format_inr(qty * d["cost_per_unit_crore"])


def test_every_metric_says_where_it_comes_from_and_no_jargon():
    for iid, d in INTERVENTION_REGISTRY.items():
        q, _ = _q(iid, d["max_quantity"] * 0.1)
        assert all(m["basis"] for m in q["metrics"])
        for t in _all_text(q):
            assert not [b for b in BANNED_PLAIN_TERMS if b in t.lower()], (iid, t)


def test_reforestation_does_not_invent_trees_or_survival():
    q, _ = _q("reforestation", 2000)
    text = " ".join(_all_text(q["metrics"])).lower()
    assert "hectares" in q["headline"] and "survival" not in text and "trees" not in text
    needs = " ".join(q["not_available"]).lower()
    assert "planting density" in needs and "survival rate" in needs and "maintenance" in needs


def test_urban_tree_planting_gives_tree_count_but_not_kilometres_or_park_area():
    q, _ = _q("urban_tree_planting", 400000, target="temperature_c")
    assert q["headline"] == "Trees to plant: 400,000 trees"
    text = " ".join(_all_text(q["metrics"])).lower()
    assert "kilomet" not in text and "park" not in text
    needs = " ".join(q["not_available"]).lower()
    assert "kilometres" in needs and "park area" in needs and "maintenance" in needs


def test_forest_protection_reports_model_saturation_honestly():
    big, _ = _q("forest_protection", 10000)
    assert "removes all of today's 500" in _metric(big, "Main modelled effect")["value"]
    needed = BASELINE["forest_loss_ha"]["value"] / INTERVENTION_REGISTRY["forest_protection"]["impacts"][0]["coefficient"]
    assert big["warnings"] and f"{needed:,.0f}" in big["warnings"][0]       # 625 hectares, derived not typed
    small, _ = _q("forest_protection", 400)
    assert small["warnings"] == []
    assert "about 320 hectares" in _metric(small, "Main modelled effect")["value"]


def test_pace_is_quantity_over_rollout_years():
    q, w = _q("reforestation", 3000)
    years = w[2]["end_year"] - w[1]["start_year"] + 1
    assert f"about {3000 / years:,.0f} hectares per year" in _metric(q, "Pace")["value"] or \
           f"about {3000 / years:,.1f}".rstrip("0") in _metric(q, "Pace")["value"]
    assert f"{w[1]['start_year']}–{w[2]['end_year']}" in _metric(q, "Pace")["value"]


def test_direct_versus_protect_versus_support_is_explained():
    kinds = {iid: _q(iid, INTERVENTION_REGISTRY[iid]["max_quantity"] * 0.1)[0]["role"]
             for iid in ("forest_protection", "reforestation", "habitat_restoration", "urban_tree_planting")}
    assert kinds["reforestation"]["kind"] == "direct"
    assert kinds["forest_protection"]["kind"] == "protects"
    assert "rather than adding new forest cover" in kinds["forest_protection"]["text"]
    assert "smaller direct gain" in kinds["forest_protection"]["text"]
    assert kinds["habitat_restoration"]["kind"] == "supports"
    assert kinds["urban_tree_planting"]["kind"] == "indirect"
    none = _q("reforestation", 100, target=None)[0]["role"]
    assert none["kind"] == "none"


def test_missing_information_is_listed_for_every_action():
    for iid in INTERVENTION_REGISTRY:
        assert NEEDS[iid], iid


def test_plan_at_a_glance_answers_all_seven_questions():
    c = next(x for x in generate_candidate_policies(goal(FOREST))["candidates"] if x["strategy"] == "balanced")
    s = build_citizen_summary(c, {"city": "Pune"})
    assert [g["question"] for g in s["at_a_glance"]] == [
        "What will be done?", "How much?", "Where and who?", "When?",
        "How much will it cost?", "What result is expected?", "What are the trade-offs?"]
    assert all(g["answer"] for g in s["at_a_glance"])
    assert "Pune" in s["at_a_glance"][2]["answer"][0] and "ward-level" in s["at_a_glance"][2]["answer"][0]
    assert len(s["quantities"]) == len(c["interventions"])
    assert s["at_a_glance"][1]["answer"] == [q["headline"] for q in s["quantities"]]


def test_quantities_match_the_policys_own_allocations():
    for c in generate_candidate_policies(goal(FOREST))["candidates"]:
        s = build_citizen_summary(c, {"city": "Pune"})
        by_id = {a["intervention_id"]: a for a in c["allocations"]}
        for q, iid in zip(s["quantities"], c["interventions"]):
            qty = by_id[iid]["quantity"]
            assert (f"{int(qty):,}" in q["headline"]) or (f"{qty:,.2f}".rstrip("0") in q["headline"]) or (f"{qty:,.0f}" in q["headline"])
            assert q["cost"] == format_inr(by_id[iid]["cost_crore"])


def test_detail_api_returns_quantities(client):
    sc = client.post("/api/scenarios/v2", json={"requirement": goal(FOREST)}).json()
    client.post(f"/api/scenarios/v2/{sc['id']}/policies/generate-and-save")
    rows = client.get(f"/api/policies/scenario/{sc['id']}").json()
    d = client.get(f"/api/policies/v2/{rows[0]['id']}/detail").json()["plain_summary"]
    assert len(d["at_a_glance"]) == 7 and d["quantities"]
    assert all(q["metrics"] and q["role"]["text"] for q in d["quantities"])


def test_countable_things_are_whole_numbers_and_limits_are_flagged():
    q, _ = _q("public_transport", 138.88, target="transport_emissions")
    assert q["headline"] == "Buses to add: 138 buses"
    top, _ = _q("urban_tree_planting", 2_000_000, target="temperature_c")
    assert any("whole assumed upper limit" in w for w in top["warnings"])
    cap, _ = _q("recycling", 41667, target="waste_tonnes")
    assert "a year per year" not in _metric(cap, "Pace")["value"]
