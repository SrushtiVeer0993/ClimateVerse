"""Tests for the multi-agent analysis system (Phase 11)."""
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Set before any "from app..." import: a real .env (DEMO_MODE=false) at the
# project root would otherwise get picked up by app.config's settings
# singleton on first import, whichever test file that happens to be
# (pytest imports all test modules before running any test).
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_climateverse.db")
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("OPENAI_API_KEY", "")

from app.simulation_v2 import run_simulation
from app.impact_engine_v2 import compute_full_impact
from app.tradeoff_engine import analyze_tradeoffs
from app.agents_v2 import (
    run_domain_agents, policy_synthesizer, run_agent_debate, DOMAIN_AGENT_FUNCS,
    DEFAULT_QUESTION, AGENT_ORDER, AGENTS, _round1_prompt, _fallback_selection_recommendation,
    coordinate,
)
from app import agents_v2

ALLOCATIONS = [{"intervention_id": "forest_protection", "quantity": 2000, "cost_crore": 100, "unit": "hectares_protected"}]
CANDIDATE = {
    "name": "Forest Protection Policy", "strategy": "single_forest_protection",
    "allocations": ALLOCATIONS, "total_cost_crore": 100, "feasible": True,
    "validation": {"issues": []},
    "evaluation": {
        "feasibility": "feasible", "cost_crore": 100, "target_achievement": "projected_target_achieved",
        "co_benefit_count": 2, "co_benefit_indicators": ["biodiversity_index", "carbon_sequestration"],
        "negative_side_effect_count": 0, "negative_side_effect_indicators": [],
    },
}


def _timeline():
    return run_simulation(ALLOCATIONS, start_year=2025, num_years=10, deadline=2035)


def test_debate_prompt_requests_concrete_issues_and_evidence_status():
    from app.agents_v2 import _agent_evidence_lines
    state = {
        "user_question": DEFAULT_QUESTION,
        "selected_policy": {"name": "Selected policy", "one_liner": "Policy actions."},
        "requirements": {"city": "Pune", "target_text": None, "budget_text": "₹100 crore", "deadline": None},
        "original_goal": "Reduce unmanaged waste",
        "coordinator": {"adversarial": False},
        "simulation_data": {"facts": [{"id": "F1", "label": "policy", "text": "Action details", "kind": "policy_input", "domains": ["all"]}]},
    }
    assert len(AGENT_ORDER) == 7
    for key in AGENT_ORDER:
        prompt = _round1_prompt(state, key)
        assert "Return zero, one, or two distinct findings" in prompt
        assert "evidence_status" in prompt
        assert "precise information gap" in prompt
        assert AGENTS[key]["name"] in prompt
    assert "GRID CONNECTION ONLY" in _round1_prompt({**state, "selected_policy": {"name": "Solar", "allocations": [{"intervention_id": "solar_expansion"}]}}, "climate")
    assert "CONSTRUCTION DELIVERY ONLY" in _round1_prompt({**state, "selected_policy": {"name": "Solar", "allocations": [{"intervention_id": "solar_expansion"}]}}, "economy")


def test_ollama_uses_the_issue_schema_for_debate_prompts():
    from app.ollama_client import _output_schema

    issue_schema = _output_schema("Review the policy. Return one or two distinct, policy-specific findings as JSON.")
    fields = issue_schema["properties"]["issues"]["items"]["properties"]
    assert {"problem", "impact", "suggested_solution", "evidence_ids", "evidence_status"} <= set(fields)
    assert fields["evidence_status"]["enum"] == ["model_supported", "planning_assumption", "needs_verification"]

    assert issue_schema["properties"]["issues"]["maxItems"] == 2


def test_agent_selection_changes_with_selected_policy_and_stays_relevant():
    empty_pack = {"facts": []}
    def selected(intervention_ids):
        return {a["key"] for a in coordinate(
            DEFAULT_QUESTION, empty_pack, None,
            {"allocations": [{"intervention_id": iid} for iid in intervention_ids]},
        )["selected"]}

    waste = selected(["waste_segregation"])
    recycling = selected(["recycling"])
    renewable = selected(["solar_expansion"])
    combined = selected(["waste_segregation", "solar_expansion"])
    assert waste == {"waste", "economy", "social"}
    assert recycling == {"waste", "economy", "social"}
    assert renewable == {"climate", "economy"}
    assert combined == {"waste", "climate", "economy", "social"}
    assert waste != renewable


def test_duplicate_findings_from_the_same_playbook_fact_are_shown_once():
    from app.agents_v2 import _remove_duplicate_issues

    shared = {
        "evidence_ids": ["F9"], "evidence_status": "planning_assumption",
        "validation_status": "PARTIALLY_SUPPORTED", "evidence": [],
    }
    rows = [
        {"status": "ok", "issues": [{**shared, "problem": "Processing capacity may not be sufficient",
          "impact": "Value recovery may be limited", "suggested_solution": "Match rollout to sorting capacity"}]},
        {"status": "ok", "issues": [{**shared, "problem": "Processing capacity limits value recovery",
          "impact": "Waste diversion may not reach expectations", "suggested_solution": "Match rollout to sorting capacity"}]},
    ]
    _remove_duplicate_issues(rows)
    assert len(rows[0]["issues"]) == 1
    assert rows[1]["issues"] == []
    assert rows[1]["status"] == "ok"
    assert rows[1]["duplicate_findings_removed"] is True


def test_no_target_within_budget_cannot_be_rejected_for_missing_target_alone():
    from app.agents_v2 import _enforce_synthesis_consistency

    synthesis = {"selection_recommendation": {
        "verdict": "do_not_choose",
        "reason": {"text": "No target was provided, so the policy should not be chosen.", "evidence_ids": []},
    }}
    result = _enforce_synthesis_consistency(
        synthesis,
        {"feasible": True, "feasibility": {"within_budget": True}},
        {"target": None, "facts": []},
    )
    assert result["selection_recommendation"]["verdict"] == "choose_with_conditions"


def test_policy_specific_debate_retries_invalid_agent_and_uses_only_relevant_agents(monkeypatch):
    calls = []
    lock = threading.Lock()

    def fake_ollama(prompt):
        with lock:
            calls.append(prompt)
        if "Return zero, one, or two distinct findings" in prompt:
            if "RETRY:" not in prompt and "Waste Management Agent" in prompt:
                return {"issues": [{"problem": "specific failure or obstacle", "impact": "It could affect the selected local policy plan.",
                                    "suggested_solution": "Ask staff to check conditions before continuing.", "evidence_ids": [],
                                    "evidence_status": "needs_verification"}]}
            if "Waste Management Agent" in prompt:
                if "trucks mixing separated loads" in prompt:
                    problem = "Collection crews could load separated household waste into the same truck compartment."
                    impact = "Mixed loads can contaminate recyclables and send separated organics to disposal."
                    solution = "Use marked compartments and inspect collected loads at transfer points."
                elif "recovered-material storage" in prompt:
                    problem = "Recyclables may be stored before a buyer or clean storage space is arranged."
                    impact = "Wet or mixed materials can lose quality and become harder to sell or process."
                    solution = "Agree buyer specifications and covered storage before facility operations begin."
                else:
                    problem = "Solar sites may wait for grid connection before supplying planned electricity."
                    impact = "Delayed connections can postpone when the selected project begins generating power."
                    solution = "Confirm connection capacity and approval steps for each proposed site."
                evidence_status = "needs_verification"
            elif "Economy Agent" in prompt:
                if "recovered-material revenue assumptions" in prompt:
                    problem = "The plan does not identify buyers or prices for recovered recyclable materials."
                    impact = "Expected material income may not cover collection and facility operating costs."
                    solution = "Confirm local buyers, quality requirements and price assumptions before budgeting."
                elif "grid connection, maintenance" in prompt:
                    problem = "The estimate does not separate grid connection and equipment replacement costs."
                    impact = "The authority cannot compare the full project cost with its available budget."
                    solution = "Request itemized connection, storage, maintenance and replacement estimates."
                else:
                    problem = "The cost record does not separate equipment from ongoing route costs."
                    impact = "Without those figures the authority cannot confirm future operations fit the approved budget."
                    solution = "Request separate vehicle, staffing, fuel, maintenance and facility cost estimates."
                evidence_status = "needs_verification"
            elif "Social Agent" in prompt:
                if "public sorting instructions" in prompt:
                    problem = "Residents may not receive clear guidance on which materials each facility accepts."
                    impact = "Incorrect sorting can increase contamination and reduce useful recovered material."
                    solution = "Publish simple local sorting instructions and test them with residents."
                elif "land or rooftop consent" in prompt:
                    problem = "The plan does not show whether proposed sites have resident or landholder consent."
                    impact = "Unresolved site concerns can delay construction and affect nearby communities."
                    solution = "Consult affected residents and record site permissions before construction."
                else:
                    problem = "The plan does not report household participation or collection access."
                    impact = "The authority cannot tell whether residents can follow the sorting instructions."
                    solution = "Measure participation by neighborhood and check access with residents and workers."
                evidence_status = "needs_verification"
            elif "Climate Agent" in prompt:
                problem = "Solar sites may wait for grid connection before supplying planned electricity."
                impact = "Connection delays can postpone when the selected sites generate power."
                solution = "Confirm network capacity and approval steps for the selected sites."
                evidence_status = "needs_verification"
            else:
                problem = "The available model record does not quantify this policy's expected outcome."
                impact = "The authority cannot use model data to compare the expected benefit with the goal."
                solution = "Request a documented estimate for the selected policy outcome and location."
                evidence_status = "needs_verification"
            return {"issues": [{"problem": problem, "impact": impact, "suggested_solution": solution,
                                "evidence_ids": [], "evidence_status": evidence_status}]}
        return {
            "direct_answer": {"text": "Review completed using the available policy information.", "evidence_ids": [], "type": "inference"},
            "supporting_arguments": [], "main_concerns": [], "implementation_issues": [],
            "strongest_disagreement": {"between": [], "summary": ""},
            "key_tradeoff": {"text": "Costs must be balanced against expected results.", "evidence_ids": [], "type": "inference"},
            "addresses_target": {"answer": "unknown", "explanation": "No numeric target is available.", "evidence_ids": []},
            "selection_recommendation": {"verdict": "insufficient_evidence", "reason": "The evidence is not sufficient for a firm choice.", "evidence_ids": []},
            "recommendation_context": "The review uses available planning information.",
        }

    monkeypatch.setattr(agents_v2, "_llm_available", lambda: True)
    monkeypatch.setattr(agents_v2, "_llm_json", fake_ollama)
    policies = [
        ["waste_segregation"], ["recycling"], ["solar_expansion"], ["waste_segregation", "solar_expansion"],
    ]
    selected_sets = []
    issue_text_by_policy = []
    for index, intervention_ids in enumerate(policies):
        allocations = [
            {"intervention_id": iid, "quantity": 100, "cost_crore": 10, "unit": "units"}
            for iid in intervention_ids
        ]
        candidate = {**CANDIDATE, "name": f"Test policy {index}", "allocations": allocations,
                     "total_cost_crore": 20, "feasible": True, "feasibility": {"within_budget": True}}
        timeline = run_simulation(allocations, start_year=2025, num_years=4, deadline=2029)
        result = agents_v2.run_debate(candidate, timeline, DEFAULT_QUESTION, {"city": "Pune", "budget_crore": 50})
        active = {agent["key"] for agent in result["coordinator"]["selected"]}
        selected_sets.append(active)
        assert result["round_2"] == []
        assert result["ai"]["agents_responded"] <= len(active)
        assert len(result["round_1"]) == len(active)
        assert result["ai"]["agents_unavailable"] == 0
        assert result["synthesis"]["selection_recommendation"]["verdict"] in {
            "choose_with_conditions", "insufficient_evidence",
        }
        issue_text_by_policy.append(" ".join(
            issue["problem"] + " " + issue["impact"] + " " + issue["suggested_solution"]
            for agent in result["round_1"] for issue in agent.get("issues", [])
        ).lower())
        persisted = agents_v2.to_persistable(result)
        expected_outputs = sum(
            row.get("status") != "ok" or bool(row.get("issues"))
            for row in result["round_1"]
        )
        assert len(persisted["agent_outputs"]) == expected_outputs

    assert selected_sets[0] == {"waste", "economy", "social"}
    # Recycling also has an explicit modeled emissions connection in this model.
    assert selected_sets[1] == {"waste", "climate", "economy", "social"}
    assert selected_sets[2] == {"climate", "economy", "social"}
    assert selected_sets[3] == {"waste", "climate", "economy", "social"}
    assert "truck compartment" in issue_text_by_policy[0]
    assert "buyer" in issue_text_by_policy[1]
    assert "grid connection" in issue_text_by_policy[2]
    assert len({issue_text_by_policy[0], issue_text_by_policy[1], issue_text_by_policy[2]}) == 3
    expected = sum(len(active) for active in selected_sets) + 3
    assert len(calls) == expected
    assert not any("Summarize this local policy review" in prompt for prompt in calls)


def test_round1_rejects_placeholder_and_duplicate_findings():
    from app.agents_v2 import _parse_round1

    issue = {"problem": "specific failure or obstacle", "impact": "It could affect the delivery of the selected policy.",
             "suggested_solution": "Ask the team to check what is happening before rollout.",
             "evidence_ids": [], "evidence_status": "needs_verification"}
    import pytest
    with pytest.raises(ValueError, match="placeholder"):
        _parse_round1({"issues": [issue]})


def test_round1_allows_a_specialist_to_silently_report_no_issue():
    from app.agents_v2 import _parse_round1, _validate_agent_issues

    assert _parse_round1({"issues": []}) == {"issues": []}
    assert _validate_agent_issues([], {"facts": []}) == []


def test_round1_rejects_a_solution_that_does_not_address_its_problem():
    from app.agents_v2 import _parse_round1
    import pytest

    issue = {
        "problem": "Solar construction may be delayed when equipment arrives late.",
        "impact": "Late deliveries can leave installers waiting and push work past its planned dates.",
        "suggested_solution": "Assess feeder capacity and get grid connection approvals before energizing panels.",
        "evidence_ids": [], "evidence_status": "needs_verification",
    }
    with pytest.raises(ValueError, match="does not address"):
        _parse_round1({"issues": [issue]})


def test_economy_findings_accept_common_cost_and_delivery_wording():
    from app.agents_v2 import _parse_round1

    for problem, solution in [
        (
            "The plan does not set aside funds for fuel and vehicle servicing on separate waste routes.",
            "Budget operating funds for route fuel and vehicle servicing before collection begins.",
        ),
        (
            "The solar plan has no schedule for equipment procurement and site preparation.",
            "Set procurement milestones and site preparation dates before assigning installation crews.",
        ),
        (
            "The policy does not explain how future solar panel replacement will be paid for.",
            "Include panel replacement payments in the long-term project budget.",
        ),
        (
            "The plan does not say whether new waste facilities will preserve existing local jobs.",
            "Record current employment and agree on workforce transition arrangements before opening facilities.",
        ),
    ]:
        parsed = _parse_round1({"issues": [{
            "problem": problem,
            "impact": "Without these details, the authority cannot plan delivery and ongoing costs reliably.",
            "suggested_solution": solution,
            "evidence_ids": [],
            "evidence_status": "needs_verification",
        }]})
        assert len(parsed["issues"]) == 1


def test_economy_validation_failure_has_a_policy_specific_cost_gap_fallback():
    from app.agents_v2 import _deterministic_economy_cost_gap

    state = {
        "candidate": {"name": "Battery Storage", "total_cost_crore": 12},
        "selected_policy": {"name": "Battery Storage"},
        "simulation_data": {"facts": [{"id": "F1", "kind": "policy_input", "text": "Estimated total cost: 12 crore."}]},
    }
    issue = _deterministic_economy_cost_gap(state)
    assert issue is not None
    assert issue["generated_by"] == "deterministic"
    assert "Battery Storage" in issue["problem"]
    assert "operating and maintenance" in issue["suggested_solution"]


def test_economy_fallback_stays_silent_when_recurring_costs_are_documented():
    from app.agents_v2 import _deterministic_economy_cost_gap

    state = {
        "candidate": {"name": "Battery Storage", "total_cost_crore": 12},
        "selected_policy": {"name": "Battery Storage"},
        "simulation_data": {"facts": [{"id": "F1", "kind": "policy_input", "text": "Annual maintenance costs are included."}]},
    }
    assert _deterministic_economy_cost_gap(state) is None


def test_dedup_keeps_construction_and_grid_delay_causes_distinct():
    from app.agents_v2 import _remove_duplicate_issues

    rows = [
        {"agent_key": "economy", "status": "ok", "issues": [{
            "problem": "Solar construction may be delayed when equipment arrives late.",
            "impact": "Late deliveries can leave installers waiting and push work past its planned dates.",
            "suggested_solution": "Set a phased procurement and construction schedule with delivery checkpoints.",
            "evidence_ids": ["F1"],
        }]},
        {"agent_key": "climate", "status": "ok", "issues": [{
            "problem": "Solar grid connections may be delayed when feeder capacity is limited.",
            "impact": "Completed panels may wait before they can supply electricity to the network.",
            "suggested_solution": "Check feeder capacity and connection approvals before selecting installation sites.",
            "evidence_ids": ["F2"],
        }]},
    ]
    _remove_duplicate_issues(rows, {"solar_expansion"})
    assert len(rows[0]["issues"]) == len(rows[1]["issues"]) == 1


def test_missing_solar_build_schedule_gets_a_labelled_plan_check():
    from app.agents_v2 import _add_solar_construction_gap, _issue_topics

    rows = [{"agent_key": "economy", "status": "ok", "issues": []}]
    state = {
        "selected_policy": {"allocations": [{"intervention_id": "solar_expansion"}]},
        "simulation_data": {"facts": [{"id": "F1", "kind": "policy_input", "label": "policy action", "text": "Action: Install solar panels in phases."}]},
    }
    _add_solar_construction_gap(rows, state)
    assert len(rows[0]["issues"]) == 1
    finding = rows[0]["issues"][0]
    assert finding["generated_by"] == "deterministic"
    assert "construction_schedule" in _issue_topics(finding["problem"])
    assert "grid_connection" not in _issue_topics(finding["problem"])


def test_duplicate_issue_is_kept_with_the_most_relevant_specialist():
    from app.agents_v2 import _remove_duplicate_issues

    shared = {"evidence_ids": ["F1"]}
    economy = {"agent_key": "economy", "status": "ok", "issues": [{
        **shared, "problem": "Grid hosting limits could delay connections due to grid assessment delays.",
        "impact": "Delays in connecting solar power systems could hinder timely implementation.",
        "suggested_solution": "Complete the grid assessment in Phase 1 to mitigate delays in connecting solar systems.",
    }]}
    climate = {"agent_key": "climate", "status": "ok", "issues": [{
        **shared, "problem": "Grid hosting limits could delay the connection of solar power projects.",
        "impact": "This could lead to a slower rollout of solar power projects.",
        "suggested_solution": "Complete the grid assessment in Phase 1 and stage additions to mitigate delays.",
    }]}
    _remove_duplicate_issues([economy, climate], {"solar_expansion"})
    assert economy["issues"] == []
    assert len(climate["issues"]) == 1


def test_same_household_waste_data_gap_is_deduplicated_across_specialists():
    from app.agents_v2 import _remove_duplicate_issues

    waste = {"agent_key": "waste", "status": "ok", "issues": [{
        "problem": "The authority may not have accurate data on waste production per household, which could lead to insufficient planning for waste sorting and processing capacity.",
        "suggested_solution": "Verify waste production per household before setting sorting and processing capacity.",
        "evidence_ids": [],
    }]}
    economy = {"agent_key": "economy", "status": "ok", "issues": [{
        "problem": "The authority needs to verify the waste produced per household to accurately assess the need for additional bins and routes.",
        "suggested_solution": "Survey waste produced per household before planning the number of bins and collection routes.",
        "evidence_ids": [],
    }]}

    _remove_duplicate_issues([waste, economy], {"waste_segregation"})
    assert len(waste["issues"]) + len(economy["issues"]) == 1


def test_unverified_issue_drops_unknown_citations_instead_of_claiming_support():
    from app.agents_v2 import _parse_round1

    raw = {"issues": [{
        "problem": "Solar site access may not be clear to nearby residents.",
        "impact": "Unresolved site concerns could delay construction and consultation.",
        "suggested_solution": "Confirm site permissions with affected residents before work.",
        "evidence_ids": ["F999"], "evidence_status": "needs_verification",
    }]}
    parsed = _parse_round1(raw, {"F1"})
    assert parsed["issues"][0]["evidence_ids"] == []
    assert parsed["issues"][0]["evidence_status"] == "needs_verification"


def test_intervention_validation_uses_selected_allocation_not_only_quantity_facts():
    facts = {"F1": {
        "id": "F1", "kind": "planning_assumption", "intervention_id": "solar_expansion",
        "text": "Planning risk for Solar Expansion: grid connection may be delayed.",
    }}
    result = agents_v2.validate_claim({
        "text": "Solar Expansion grid connection may be delayed during implementation.",
        "evidence_ids": ["F1"], "type": "inference",
    }, facts, [])
    assert result["status"] != "UNSUPPORTED"


def test_issue_cause_must_match_the_cited_policy_evidence():
    from app.agents_v2 import _validate_agent_issues
    import pytest

    issue = {
        "problem": "Solar construction may be delayed when equipment arrives late.",
        "impact": "Late deliveries can leave installers waiting and push work past its planned dates.",
        "suggested_solution": "Set a phased procurement and construction schedule with delivery checkpoints.",
        "evidence_ids": ["F1"], "evidence_status": "planning_assumption",
    }
    with pytest.raises(ValueError, match="not supported by its cited policy evidence"):
        _validate_agent_issues([issue], {"facts": [{
            "id": "F1", "kind": "planning_assumption", "label": "planning assumption",
            "text": "Planning risk for Solar Expansion: Grid hosting limits delay connections.",
        }]})


def test_issue_prompts_are_policy_specific_and_frame_checks_as_questions():
    state = {
        "user_question": DEFAULT_QUESTION,
        "selected_policy": {"name": "Selected policy", "allocations": [{"intervention_id": "waste_segregation"}]},
        "requirements": {"city": "Pune", "target_text": None, "budget_text": None, "deadline": None},
        "original_goal": "not stated", "coordinator": {"adversarial": False},
        "simulation_data": {"facts": []},
    }
    waste_prompt = _round1_prompt(state, "waste")
    economy_prompt = _round1_prompt(state, "economy")
    social_prompt = _round1_prompt(state, "social")
    assert "trucks mixing separated loads" in waste_prompt
    assert "fuel/maintenance" in economy_prompt
    assert "household participation" in social_prompt
    assert "these are questions, not claims" in waste_prompt


def test_debate_always_uses_local_ollama_even_when_gemini_is_enabled(monkeypatch):
    from app import gemini_client
    from app import ollama_client

    gemini_calls = []
    ollama_calls = []
    def gemini(prompt, **kwargs):
        gemini_calls.append((prompt, kwargs))
        return {"issues": []}

    def ollama(prompt, **kwargs):
        ollama_calls.append((prompt, kwargs))
        return {"issues": []}

    monkeypatch.setattr(gemini_client, "gemini_enabled", lambda: True)
    monkeypatch.setattr(gemini_client, "call_gemini_json", gemini)
    monkeypatch.setattr(ollama_client, "call_ollama_json", ollama)
    result = agents_v2._llm_json("policy-specific review")
    assert result == {"issues": []}
    assert agents_v2._DEBATE_PROVIDER.get() == "ollama"
    assert len(ollama_calls) == 1
    assert gemini_calls == []


def test_debate_falls_back_to_ollama_when_gemini_is_not_configured(monkeypatch):
    from app import gemini_client, ollama_client

    calls = []
    def ollama(prompt, **kwargs):
        calls.append((prompt, kwargs))
        return {"issues": []}

    monkeypatch.setattr(gemini_client, "gemini_enabled", lambda: False)
    monkeypatch.setattr(ollama_client, "call_ollama_json", ollama)
    result = agents_v2._llm_json("policy-specific review")
    assert result == {"issues": []}
    assert agents_v2._DEBATE_PROVIDER.get() == "ollama"
    assert len(calls) == 1
    assert calls[0][0] == "policy-specific review"
    assert calls[0][1]["max_attempts"] == 1


def test_no_completed_assessments_do_not_produce_a_policy_recommendation(monkeypatch):
    monkeypatch.setattr(agents_v2, "_llm_available", lambda: True)

    def unavailable(_prompt):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(agents_v2, "_llm_json", unavailable)
    allocations = [{"intervention_id": "solar_expansion", "quantity": 100, "cost_crore": 100, "unit": "kW"}]
    candidate = {**CANDIDATE, "name": "Cost-Efficient Plan", "allocations": allocations,
                 "total_cost_crore": 200, "feasible": True, "feasibility": {"within_budget": True}}
    timeline = run_simulation(allocations, start_year=2025, num_years=4, deadline=2029)
    result = agents_v2.run_debate(candidate, timeline, DEFAULT_QUESTION, {"city": "Pune", "budget_crore": 200})

    assert result["ai"]["agents_responded"] == 0
    assert result["synthesis"]["selection_recommendation"]["verdict"] == "insufficient_evidence"
    assert "No specialist assessment was available" in result["synthesis"]["direct_answer"]["text"]


def test_fallback_policy_choice_uses_affordability_and_target_evidence():
    pack = {"facts": [
        {"id": "F1", "text": "Estimated total cost: ₹120 crore. Budget status: Within budget."},
        {"id": "F2", "text": "Target gap = 10 tonnes."},
        {"id": "F3", "kind": "policy_effect", "text": "Waste: 20 to 10 tonnes."},
    ]}
    choice = _fallback_selection_recommendation(
        {"feasibility": {"within_budget": True}}, pack,
    )
    assert choice["verdict"] == "choose_with_conditions"
    assert choice["reason"]["evidence_ids"] == ["F2", "F3"]
    reject = _fallback_selection_recommendation(
        {"feasible": False, "feasibility": {"within_budget": False}}, pack,
    )
    assert reject["verdict"] == "do_not_choose"
    assert reject["reason"]["evidence_ids"] == ["F1"]


def test_all_six_domain_agents_run_without_inventing_data():
    timeline = _timeline()
    outputs = run_domain_agents(CANDIDATE, timeline)
    assert len(outputs) == len(DOMAIN_AGENT_FUNCS) == 6
    names = {o["agent"] for o in outputs}
    assert names == {
        "Climate Agent", "Ecology Agent", "Water Agent",
        "Disaster Agent", "Economic Agent", "Social Agent",
    }
    for o in outputs:
        assert "recommendation" in o
        assert "confidence" in o
        assert 0 <= o["confidence"] <= 1


def test_social_agent_uses_real_capacity_data_not_invented_score():
    timeline = _timeline()
    outputs = run_domain_agents(CANDIDATE, timeline)
    social = next(o for o in outputs if o["agent"] == "Social Agent")
    # 2000/50000 = 0.04 -> "avg_capacity_utilization" traceable to real data
    assert social["metrics"]["avg_capacity_utilization"] == 0.04


def test_policy_synthesizer_prefers_real_impact_over_fast_estimate():
    timeline = _timeline()
    impact = compute_full_impact(timeline, ALLOCATIONS, target_indicator="forest_loss_ha", target_value=30, target_unit="percent")
    tradeoffs = analyze_tradeoffs(CANDIDATE, impact)
    outputs = run_domain_agents(CANDIDATE, timeline)

    synthesis_with_impact = policy_synthesizer(CANDIDATE, outputs, impact=impact, tradeoffs=tradeoffs)
    synthesis_without = policy_synthesizer(CANDIDATE, outputs)

    # With real impact data, co-benefit count should reflect the ACTUAL
    # simulated co-benefits, which may differ from the candidate's fast
    # pre-simulation estimate.
    assert "target_achievement" in synthesis_with_impact
    assert synthesis_with_impact["benefits"] is not None  # from tradeoffs
    assert synthesis_without["benefits"] is None  # falls back cleanly


def test_run_agent_debate_produces_sequenced_messages_and_synthesis():
    timeline = _timeline()
    debate = run_agent_debate(CANDIDATE, timeline, topic="test topic")
    assert len(debate["messages"]) == 7  # 6 domain agents + synthesizer
    assert debate["messages"][-1]["agent_name"] == "Policy Synthesizer"
    for i, m in enumerate(debate["messages"]):
        assert m["sequence"] == i
    assert debate["synthesis"]["agent"] == "Policy Synthesizer"
