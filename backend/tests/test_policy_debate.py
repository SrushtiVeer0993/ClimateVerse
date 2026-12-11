"""Debate: coordinator -> agents -> cross-challenge -> evidence validation -> synthesis.

The LLM is replaced by a scripted function so every stage and failure path is tested
deterministically. These tests do NOT call Gemini."""
import logging
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_climateverse.db")
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("GEMINI_API_KEY", "")

from fastapi.testclient import TestClient  # noqa: E402

import app.agents_v2 as A  # noqa: E402
from app.copilot import GeminiError, analyze_message  # noqa: E402
from app.simulation_v2 import run_simulation  # noqa: E402

FOREST = "Increase forest cover in Pune to 30% by 2045 with a budget of ₹500 crore"


@pytest.fixture(scope="session")
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c


class ScriptedLLM:
    """Stands in for Gemini. Records every prompt; behaviour is configurable per test."""

    def __init__(self, fail_roles=(), fail_synth=False, bad_json_roles=(), bad_claim=None):
        self.prompts, self.fail_roles, self.fail_synth = [], set(fail_roles), fail_synth
        self.bad_json_roles, self.bad_claim = set(bad_json_roles), bad_claim

    @staticmethod
    def _cite(prompt, word):
        ids = re.findall(r"\[(F\d+)\] \([^)]*\) ([^\n]*)", prompt)
        return [i for i, t in ids if word.lower() in t.lower()][:1] or [ids[0][0]]

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if "BATCHED ROUND 2" in prompt:
            agents = re.findall(r"^AGENT: ([A-Za-z ]+Agent)", prompt, re.M)
            challenge_ids = re.findall(r"^- (C\d+):", prompt, re.M)
            challenge_id = challenge_ids[0] if challenge_ids else "C1"
            return {
                "responses": [
                    {
                        "agent": name,
                        "challenge_id": challenge_id,
                        "response": "The challenge is acknowledged against the cited policy evidence.",
                        "revised_position": "mixed",
                        "revision_reason": "The evidence supports a qualified position.",
                        "outcome": "revised",
                        "claims": [{
                            "text": "The estimated cost is in the evidence.",
                            "evidence_ids": self._cite(prompt, "Estimated total cost"),
                            "type": "fact",
                        }],
                    }
                    for name in agents
                ]
            }
        if "Policy Synthesizer" in prompt:
            if self.fail_synth:
                raise GeminiError("unavailable", "Gemini service unavailable (HTTP 503)", 503)
            return {
                "direct_answer": {"text": "Based on the available modelled evidence, the policy closes only a small part of the target gap.",
                                  "evidence_ids": self._cite(prompt, "Target gap"), "type": "inference"},
                "supporting_arguments": [{"text": "It protects forest in the model.", "evidence_ids": self._cite(prompt, "Estimated total cost"), "type": "fact"}],
                "main_concerns": [{"text": "It would cut temperature by 99.9%.", "evidence_ids": [], "type": "fact"}],
                "strongest_disagreement": {"between": ["Economy Agent", "Ecology Agent"], "summary": "They differ on value for money."},
                "key_tradeoff": {"text": "Cost against modest target progress.", "evidence_ids": self._cite(prompt, "Estimated total cost"), "type": "inference"},
                "addresses_target": {"answer": "partly", "explanation": "Only part of the gap is closed.", "evidence_ids": self._cite(prompt, "Target gap")},
                "alternative": None, "recommendation_context": "Based on the available modelled evidence, ...",
            }
        if "CROSS-DOMAIN CHALLENGE STAGE" in prompt:
            return {"challenges": [{"id": "C1", "topic": "Cost versus ecological benefits",
                    "source_agent": "Economy Agent", "challenged_agents": ["Ecology Agent"],
                    "claim_quote": "The estimated cost is in the evidence.",
                    "tension": "The ecological assessment should account for the stated cost.",
                    "evidence_ids": self._cite(prompt, "Estimated total cost")} ]}
        role = re.search(r"Your role: ([A-Za-z ]+Agent)", prompt).group(1)
        if role in self.fail_roles:
            raise GeminiError("unavailable", "Gemini service unavailable (HTTP 503)", 503)
        if role in self.bad_json_roles:
            return {"position": "great", "answer": ""}
        extra = [{"text": self.bad_claim, "evidence_ids": [], "type": "fact"}] if self.bad_claim else []
        if "ROUND 2" in prompt:
            others = re.findall(r"^- ([A-Za-z ]+Agent) \(position", prompt, re.M)
            return {"challenge_to": others[0] if others else None, "challenge": "That ignores the target gap.",
                    "response": "Cost is a fair point.", "revised_position": "mixed", "revision_reason": "Evidence cuts both ways.",
                    "claims": [{"text": "The target gap is only partly closed.", "evidence_ids": self._cite(prompt, "Target gap"), "type": "fact"}] + extra}
        pos = {"Economy Agent": "concerned", "Ecology Agent": "supportive"}.get(role, "neutral")
        return {"position": pos, "answer": f"{role} answer.", "supporting_points": ["a"], "concerns": ["b"],
                "implementation_risks": ["r"], "mitigations": ["m"],
                "monitoring_metrics": ["metric"], "direct_effects": ["direct"],
                "indirect_effects": ["indirect"],
                "claims": [{"text": "The estimated cost is in the evidence.", "evidence_ids": self._cite(prompt, "Estimated total cost"), "type": "fact"}] + extra,
                "uncertainties": ["u"]}


@pytest.fixture
def llm(monkeypatch):
    fake = ScriptedLLM()
    monkeypatch.setattr(A, "_llm_json", fake)
    monkeypatch.setattr(A, "_llm_available", lambda: True)
    return fake


def use(monkeypatch, **kw):
    fake = ScriptedLLM(**kw)
    monkeypatch.setattr(A, "_llm_json", fake)
    monkeypatch.setattr(A, "_llm_available", lambda: True)
    monkeypatch.setattr(A, "require_local_model", lambda: None)
    import app.routers.agents_v2 as route
    monkeypatch.setattr(route, "require_local_model", lambda: None)
    return fake


@pytest.fixture(scope="module")
def forest():
    """A persisted-style candidate + simulation + scenario context for the forest example."""
    from app.policy_engine_v2 import generate_candidate_policies
    req = analyze_message(FOREST)["structured_requirement"]
    cands = generate_candidate_policies(req)["candidates"]
    cand = next(c for c in cands if c["strategy"] == "highest_impact")
    tl = run_simulation(cand["allocations"], start_year=2025, num_years=10, deadline=2045)
    ctx = {"city": "Pune", "budget_crore": 500, "deadline": 2045, "target_indicator": "forest_cover_pct", "action": "increase"}
    return cand, tl, ctx, cands


def debate(forest, question, comparison=None):
    cand, tl, ctx, _ = forest
    return A.run_debate(cand, tl, question, ctx, comparison=comparison)


# ---------------- evidence: target terminology, attribution ----------------

def test_target_numbers_are_kept_apart_and_gap_closed_is_defined(forest):
    gap = A.target_gap_info(forest[0])
    assert (gap["baseline"], gap["target_level"], gap["gap"]) == (21.0, 30.0, 9.0)
    assert gap["improvement"] == pytest.approx(0.2, abs=0.01)
    assert gap["gap_closed_pct"] == pytest.approx(gap["improvement"] / 9.0 * 100)
    text = " ".join(f["text"] for f in A.build_evidence_pack(*forest[:3])["facts"])
    assert "Share of the target gap closed = improvement ÷ gap" in text and "Target gap = target level − starting level" in text


def test_policy_effect_is_separated_from_background_trend(forest):
    facts = A.build_evidence_pack(*forest[:3])["facts"]
    background = [f for f in facts if f["kind"] == "background_trend"]
    assert background and all("none of that change is attributable to the policy" in f["text"] for f in background)
    attributable = [f for f in facts if f["kind"] == "simulation" and "Attributable to the policy" in f["text"]]
    assert attributable and all("with no policy" in f["text"] for f in attributable)   # from the no-policy run


def test_simulation_window_shorter_than_deadline_is_flagged(forest):
    sim = next(f for f in A.build_evidence_pack(*forest[:3])["facts"] if f["text"].startswith("Simulation window"))
    assert "later than the simulation window" in sim["text"]


def test_direct_versus_protecting_effects_and_missing_data_are_in_the_evidence(forest):
    facts = " ".join(f["text"] for f in A.build_evidence_pack(*forest[:3])["facts"])
    assert "Protects rather than adds" in facts or "Directly improves your goal" in facts
    assert "Not available from the current model" in facts


def test_every_fact_is_labelled_and_internal_ids_are_not_exposed(forest):
    facts = A.build_evidence_pack(*forest[:3])["facts"]
    assert all(f["label"] for f in facts)
    assert not [f for f in facts if re.search(r"forest_loss_ha|forest_cover_pct|capacity_utilization|implementation_difficulty", f["text"])]
    assert A._readable("forest_loss_ha is high") == "annual forest loss is high"


# ---------------- validator ----------------

def _v(claim, facts):
    by_id = {f["id"]: f for f in facts}
    nums = [n for f in facts for n in A._numbers(f["text"])]
    return A.validate_claim(claim, by_id, nums)


FACTS = [{"id": "F1", "kind": "policy_effect", "text": "Forest Cover: 21% → 21.2%"},
         {"id": "F2", "kind": "background_trend", "text": "Average Temperature changes from 27.5 °C to 28 °C as a background trend."},
         {"id": "F3", "kind": "policy_input", "text": "Estimated total cost: ₹500 crore."}]


def test_validator_statuses():
    assert _v({"text": "Forest cover reaches 21.2%.", "evidence_ids": ["F1"], "type": "fact"}, FACTS)["status"] == "SUPPORTED"
    assert _v({"text": "Forest cover reaches 25%.", "evidence_ids": ["F1"], "type": "fact"}, FACTS)["status"] == "UNSUPPORTED"
    assert _v({"text": "The budget is 500.", "evidence_ids": ["F1"], "type": "fact"}, FACTS)["status"] == "PARTIALLY_SUPPORTED"
    assert _v({"text": "The budget is 500.", "evidence_ids": [], "type": "fact"}, FACTS)["status"] == "PARTIALLY_SUPPORTED"
    assert _v({"text": "It saves 12 million trees.", "evidence_ids": [], "type": "fact"}, FACTS)["status"] == "UNSUPPORTED"
    assert _v({"text": "Enforcement may be weak.", "evidence_ids": [], "type": "assumption"}, FACTS)["status"] == "UNKNOWN"
    assert _v({"text": "Cost is shown.", "evidence_ids": ["NOPE"], "type": "fact"}, FACTS)["status"] == "UNKNOWN"


def test_validator_blocks_crediting_the_policy_with_a_background_trend():
    r = _v({"text": "This policy reduces temperature.", "evidence_ids": ["F2"], "type": "fact"}, FACTS)
    assert r["status"] == "UNSUPPORTED" and "background trend" in " ".join(r["notes"])


def test_validator_downgrades_overclaims():
    r = _v({"text": "This guarantees the cost is covered.", "evidence_ids": ["F3"], "type": "fact"}, FACTS)
    assert r["status"] == "PARTIALLY_SUPPORTED" and "modelled estimate" in " ".join(r["notes"])


def test_short_simulation_does_not_support_a_later_deadline_claim():
    facts = [
        {"id": "F1", "kind": "unavailable", "text": "Simulation window: 2025–2035."},
        {"id": "F2", "kind": "policy_input", "text": "Your deadline: 2041."},
    ]
    r = _v({"text": "Forest cover will reach 30% by 2041.", "evidence_ids": ["F1", "F2"], "type": "fact"}, facts)
    assert r["status"] == "UNSUPPORTED" and "only covers through 2035" in " ".join(r["notes"])


def test_full_buildout_and_time_horizon_values_are_reported_as_different(forest):
    candidate, timeline, ctx = forest[:3]
    candidate = {**candidate, "primary_impact": {"indicator": "forest_cover_pct", "baseline": 21.0,
                                                    "projected": 21.08, "absolute_change": 0.08, "unit": "%"}}
    pack = A.build_evidence_pack(candidate, timeline, ctx)
    conflict = next(c for c in pack["metric_conflicts"] if c["indicator"] == "forest_cover_pct")
    assert conflict["full_buildout"] == 21.08
    assert conflict["policy_sim"] != conflict["full_buildout"]
    assert "different quantities" in conflict["text"]


def test_challenge_parser_discards_claims_that_do_not_reference_agents(forest):
    assessments = [{"agent": "Climate Agent", "status": "ok", "answer": "Emissions change is not quantified."}]
    parsed = A._parse_challenges({"challenges": [{
        "id": "C1", "source_agent": "Climate Agent", "challenged_agents": ["Ecology Agent"],
        "claim_quote": "This policy creates 100000 jobs", "tension": "Unsupported claim",
    }]}, [a["name"] for a in A.AGENTS.values()], assessments)
    assert parsed == []


# ---------------- coordinator ----------------

def test_coordinator_picks_relevant_agents(forest):
    pack = A.build_evidence_pack(*forest[:3])
    sel = lambda q: [a["key"] for a in A.coordinate(q, pack, "forest_cover_pct")["selected"]]  # noqa: E731
    assert "economy" in sel("Is this policy affordable?")
    assert "water" in sel("Could this policy worsen water stress?")
    env = sel("What are the environmental benefits?")
    assert "climate" in env and "ecology" in env
    assert "economy" in sel("Why should we NOT choose this policy?")
    for q in ("Is this policy affordable?", "hello", "Could this policy worsen water stress?"):
        assert A.MIN_AGENTS <= len(sel(q)) <= A.MAX_AGENTS
    plan = A.coordinate("Is this policy affordable?", pack, "forest_cover_pct")
    assert all(a["reason"] for a in plan["selected"]) and not plan["skipped"]
    assert len(plan["selected"]) == 6


# ---------------- the debate itself ----------------

def test_question_policy_and_requirements_reach_every_agent(forest, llm):
    q = "Is this policy affordable given water constraints?"
    result = debate(forest, q)
    r1 = [p for p in llm.prompts if "ROUND 1: give your independent position" in p and "FORMAT CORRECTION" not in p]
    assert len(r1) == len(result["coordinator"]["selected"]) == 6
    for p in r1:
        assert q in p and "Answer the user's debate question from your domain perspective" in p
        assert "Highest-Impact Plan" in p and "target = Increase Forest Cover to at least 30%" in p
        assert "ORIGINAL USER GOAL" in p and "Increase Forest Cover to at least 30%" in p
        assert "budget = ₹500 crore" in p and "deadline = 2045" in p and "city = Pune" in p
        assert "Target gap" in p     # evidence is attached, not just the topic
    assert {re.search(r"Your role: ([^(]+)", p).group(1).strip() for p in r1} == {a["name"] for a in A.AGENTS.values()}


def test_round_two_agents_see_other_agents_arguments(forest, llm):
    result = debate(forest, "Can this policy realistically achieve the target?")
    r2 = [p for p in llm.prompts if "BATCHED ROUND 2" in p]
    successful = [r for r in result["round_1"] if r["status"] == "ok"]
    expected_responders = {
        name
        for challenge in result["challenges"]
        for name in [challenge["source_agent"], *challenge["challenged_agents"]]
        if name
    }
    assert len(r2) == 1
    for p in r2:
        assert "CHALLENGES:" in p and "ORIGINAL POSITION:" in p
    assert all(r["agent"] in expected_responders for r in result["round_2"])
    assert all(r["revised_position"] in A.POSITIONS for r in result["round_2"])
    assert result["challenges"] and all(c["references_real_claim"] for c in result["challenges"])
    real_claims = " ".join(c["text"] for r in result["round_1"] for c in r.get("claims", []))
    assert all(c["claim_quote"].lower() in real_claims.lower() for c in result["challenges"])


def test_agents_can_disagree_nothing_is_scripted_positive(forest, llm):
    result = debate(forest, "Is this policy affordable?")
    positions = {r["position"] for r in result["round_1"]}
    assert len(positions) > 1                       # the agents were not all told the same stance
    assert "Do NOT be positive by default" in llm.prompts[0]


def test_critical_questions_put_agents_in_critic_mode(forest, llm):
    result = debate(forest, "Why should we NOT choose this policy?")
    assert result["coordinator"]["adversarial"]
    agent_prompts = [p for p in llm.prompts if "Your role:" in p]
    assert agent_prompts and all("actively look for weaknesses" in p for p in agent_prompts)
    llm.prompts.clear()
    neutral = debate(forest, "Is this policy affordable?")
    assert not neutral["coordinator"]["adversarial"]
    assert not any("actively look for weaknesses" in p for p in llm.prompts)


def test_unsupported_numbers_are_flagged_and_kept_out_of_the_final_answer(forest, monkeypatch):
    use(monkeypatch, bad_claim="It will plant 12 million trees.")
    result = debate(forest, "Can this policy realistically achieve the target?")
    summary = result["evidence_validation"]["summary"]
    assert summary["UNSUPPORTED"] >= 2
    assert any("12" in c["claim"] and c["status"] == "UNSUPPORTED" for c in result["evidence_validation"]["claims"])
    removed = result["evidence_validation"]["removed_from_final"]
    assert any("99.9" in r["text"] for r in removed)               # synthesizer's invented number dropped
    final = " ".join(s["text"] for s in result["synthesis"]["main_concerns"] + result["synthesis"]["supporting_arguments"])
    assert "99.9" not in final


def test_one_agent_failure_does_not_stop_the_debate_or_invent_its_answer(forest, monkeypatch):
    use(monkeypatch, fail_roles={"Ecology Agent"})
    result = debate(forest, "What are the environmental benefits?")
    down = next(r for r in result["round_1"] if r["agent"] == "Ecology Agent")
    assert down["status"] == "unavailable" and down["error"]["category"] == "unavailable"
    assert "answer" not in down and "position" not in down and "claims" not in down      # nothing fabricated
    assert all(r["agent"] != "Ecology Agent" for r in result["round_2"])
    assert result["ai"]["agents_responded"] == result["ai"]["agents_selected"] - 1
    assert result["synthesis"]["generated_by"] == "ai"
    assert result["consensus"]["responding_agents"] == result["ai"]["agents_responded"]


def test_malformed_agent_reply_is_reported_not_trusted(forest, monkeypatch):
    use(monkeypatch, bad_json_roles={"Climate Agent"})
    result = debate(forest, "What are the environmental benefits?")
    bad = next(r for r in result["round_1"] if r["agent"] == "Climate Agent")
    assert bad["status"] == "unavailable" and bad["error"]["category"] == "malformed_response"


def test_invalid_position_gets_one_format_repair_retry(forest, monkeypatch):
    model = ScriptedLLM()

    def invalid_position_once(prompt):
        if "Your role: Disaster Agent" in prompt and "ROUND 1:" in prompt and "FORMAT CORRECTION" not in prompt:
            result = model(prompt)
            result["position"] = "positive"
            return result
        return model(prompt)

    monkeypatch.setattr(A, "_llm_json", invalid_position_once)
    monkeypatch.setattr(A, "_llm_available", lambda: True)
    result = debate(forest, "What are the environmental benefits?")
    disaster = next(r for r in result["round_1"] if r["agent"] == "Disaster Agent")
    assert disaster["status"] == "ok"
    assert any("FORMAT CORRECTION" in prompt for prompt in model.prompts)


def test_synthesizer_gets_a_larger_output_limit(monkeypatch):
    from app import ollama_client

    calls = []

    def fake_call(prompt, **kwargs):
        calls.append(kwargs)
        return {}

    monkeypatch.setattr(ollama_client, "call_ollama_json", fake_call)
    A._llm_json("You are the Policy Synthesizer")
    A._llm_json("You are the Climate Agent")
    assert calls == [
        {"temperature": 0.2, "num_predict": 768, "timeout": 30.0},
        {"temperature": 0.2, "num_predict": 512, "timeout": 30.0},
    ]


def test_ollama_retries_malformed_json_once(monkeypatch):
    from app import ollama_client

    calls = []
    token_limits = []

    def fake_chat(prompt, *args):
        calls.append(prompt)
        token_limits.append(args[1])
        return '{"answer":' if len(calls) == 1 else '{"answer":"valid"}'

    monkeypatch.setattr(ollama_client, "_chat_via_http", fake_chat)
    assert ollama_client.call_ollama_json("original prompt") == {"answer": "valid"}
    assert len(calls) == 2
    assert "previous response was incomplete or malformed" in calls[1]
    assert token_limits[1] > token_limits[0]


def test_ollama_classifies_truncated_json_after_retry(monkeypatch):
    from app import ollama_client

    calls = []

    def fake_chat(prompt, *args):
        calls.append(prompt)
        return 'prefix {"answer":'

    monkeypatch.setattr(ollama_client, "_chat_via_http", fake_chat)
    with pytest.raises(ollama_client.OllamaError) as error:
        ollama_client.call_ollama_json("original prompt")
    assert error.value.category == "invalid_json"
    assert len(calls) == 2
    assert "after one retry" in str(error.value)


def test_ollama_retries_transient_failure_once_without_changing_prompt(monkeypatch):
    from app import ollama_client

    prompts = []

    def fail_once(prompt, *args):
        prompts.append(prompt)
        if len(prompts) == 1:
            raise ollama_client.OllamaError("timeout", "request timed out")
        return '{"answer":"valid"}'

    monkeypatch.setattr(ollama_client, "_chat_via_http", fail_once)
    assert ollama_client.call_ollama_json("original prompt") == {"answer": "valid"}
    assert prompts == ["original prompt", "original prompt"]


def test_synthesizer_failure_returns_a_data_only_result_not_a_crash(forest, monkeypatch):
    use(monkeypatch, fail_synth=True)
    result = debate(forest, "Is this policy affordable?")
    assert result["synthesis"]["generated_by"] == "data_only"
    assert any("Data-only summary" in n for n in result["notes"])
    assert result["synthesis"]["direct_answer"]["text"].startswith("Based on the available modelled evidence")


def test_all_agents_down_still_returns_a_structured_result(forest, monkeypatch):
    use(monkeypatch, fail_roles={a["name"] for a in A.AGENTS.values()})
    result = debate(forest, "Is this policy affordable?")
    assert result["round_2"] == [] and result["consensus"]["label"] == "Not enough agents responded"
    assert any("Challenge stage skipped" in n for n in result["notes"])
    assert result["synthesis"]["generated_by"] == "data_only"


def test_without_an_ai_service_agents_are_marked_unavailable(forest, monkeypatch):
    monkeypatch.setattr(A, "_llm_available", lambda: False)
    result = debate(forest, "Is this policy affordable?")      # no LLM fixture: DEMO_MODE / no key
    assert result["ai"]["available"] is False
    assert all(r["status"] == "unavailable" and r["error"]["category"] == "not_configured" for r in result["round_1"])
    assert all("answer" not in r for r in result["round_1"])
    assert result["synthesis"]["generated_by"] == "data_only"


def test_debate_stages_are_logged_in_order(forest, llm, caplog):
    with caplog.at_level(logging.INFO, logger="app.agents_v2"):
        debate(forest, "Is this policy affordable?")
    stages = [m.split("| ")[1].strip() for m in (r.getMessage() for r in caplog.records) if m.startswith("DEBATE ")]
    order = ["STARTED", "PREPARED", "INDEPENDENT ASSESSMENTS", "CROSS-DOMAIN CHALLENGE", "EVIDENCE VALIDATION", "FINAL SYNTHESIS"]
    positions = [stages.index(s) for s in order]
    assert positions == sorted(positions)


def test_each_debate_has_isolated_state(forest, monkeypatch):
    seen = {}

    def llm(prompt):
        q = re.search(r"USER QUESTION: ([^\n]+)", prompt).group(1)
        seen.setdefault(q, set()).add(re.findall(r"USER QUESTION: ([^\n]+)", prompt)[0])
        return ScriptedLLM()(prompt)

    monkeypatch.setattr(A, "_llm_json", llm)
    monkeypatch.setattr(A, "_llm_available", lambda: True)
    questions = ["Is this policy affordable?", "Could this policy worsen water stress?", "What are the main implementation risks?"]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda q: debate(forest, q), questions))
    assert [r["question"] for r in results] == questions
    assert len({r["debate_id"] for r in results}) == 3
    assert all(len(v) == 1 for v in seen.values())


# ---------------- consensus is a transparent label, never a made-up number ----------------

def _r(agent, pos, status="ok"):
    return {"agent": agent, "status": status, "position": pos, "revised_position": pos}


def test_consensus_labels_are_derived_from_counts():
    c = A.compute_consensus
    assert c([_r("a", "supportive"), _r("b", "supportive"), _r("c", "supportive")], [], [])["label"] == "Mostly supportive"
    assert c([_r("a", "concerned"), _r("b", "concerned"), _r("c", "mixed")], [], [])["label"] == "Mostly concerned"
    assert c([_r("a", "supportive"), _r("b", "concerned")], [], [])["label"] == "Divided"
    assert c([_r("a", "neutral"), _r("b", "mixed")], [], [])["label"] == "Mixed"
    assert c([_r("a", "supportive")], [], [])["label"] == "Not enough agents responded"
    assert c([_r("a", "supportive", "unavailable"), _r("b", "supportive")], [], [])["responding_agents"] == 1
    out = c([_r("a", "supportive"), _r("b", "concerned")], [], [])
    assert not re.search(r"\d+\s*%", out["label"]) and "1 supportive, 1 concerned" in out["explanation"]
    revised = c([_r("a", "supportive"), _r("b", "supportive")], [{**_r("a", "concerned"), "revised_position": "concerned"}], [])
    assert revised["final_positions"]["a"] == "concerned"      # Round 2 revision counts


def test_no_made_up_confidence_in_the_debate_output(forest, llm):
    result = debate(forest, "Is this policy affordable?")
    assert not [k for r in result["round_1"] + result["round_2"] for k in r if k == "confidence"]
    assert "Aggregate agent confidence" not in str(result)


# ---------------- policy comparison ----------------

def _metrics(forest):
    cands = forest[3]
    return [A.policy_metrics(f"id{i}", c["name"], c) for i, c in enumerate(cands)]


def test_alternative_is_chosen_from_policy_data_and_the_reason_is_stated(forest):
    ms = _metrics(forest)
    sel, others = ms[0], ms[1:]
    best = A.choose_alternative(sel, others, "Would another policy be better?")
    assert best["how"] == "best_match" and "closes the largest share of the target gap" in best["why"]
    top = max(others, key=lambda o: (o["gap_closed_pct"] or 0, o["improved_count"], -o["cost_crore"]))
    assert best["policy"]["id"] == top["id"]
    cheap = A.choose_alternative(sel, others, "Is another option cheaper?")
    assert cheap["policy"]["cost_crore"] == min(o["cost_crore"] for o in others if o["within_budget"] is not False)
    chosen = A.choose_alternative(sel, others, "anything", explicit_id=others[-1]["id"])
    assert chosen["how"] == "chosen_by_you" and chosen["policy"]["id"] == others[-1]["id"]
    named = A.choose_alternative(sel, others, f"Why not {others[2]['name']}?")
    assert named["how"] == "named_in_question" and named["policy"]["id"] == others[2]["id"]


def test_comparison_table_and_plain_differences(forest):
    ms = _metrics(forest)
    comp = A.build_comparison(ms[0], A.choose_alternative(ms[0], ms[1:], "Would another policy be better?"))
    labels = [r["label"] for r in comp["rows"]]
    for needed in ("Estimated cost", "Share of the target gap closed", "Implementation difficulty", "Timeline", "Main trade-off"):
        assert needed in labels
    assert any("appears better for the specific goal" in d for d in comp["differences"]) or any("closes more of the gap" in d for d in comp["differences"])
    assert A.build_comparison(ms[0], None) is None


def test_comparison_input_is_ignored_and_policy_context_is_preserved(forest, llm):
    ms = _metrics(forest)
    comp = A.build_comparison(ms[0], A.choose_alternative(ms[0], ms[1:], "Would another policy be better?"))
    result = debate(forest, "Would another policy be better?", comparison=comp)
    assert "comparison" not in result
    assert all("Alternative policy" not in p for p in llm.prompts if "ROUND 1" in p)


# ---------------- API ----------------

@pytest.fixture(scope="module")
def saved(client):
    req = analyze_message(FOREST)["structured_requirement"]
    sc = client.post("/api/scenarios/v2", json={"requirement": req}).json()
    client.post(f"/api/scenarios/v2/{sc['id']}/policies/generate-and-save")
    rows = client.get(f"/api/policies/scenario/{sc['id']}").json()
    client.post(f"/api/policies/v2/{rows[0]['id']}/simulate", json={"start_year": 2025, "num_years": 10})
    return rows


def test_context_endpoint_carries_the_selected_policy_and_questions(client, saved):
    ctx = client.get(f"/api/agents/v2/{saved[0]['id']}/context").json()
    pol = ctx["policy"]
    assert pol["name"] == saved[0]["name"] and pol["budget_text"] == "₹500 crore"
    assert pol["target_text"] == "Increase Forest Cover to at least 30%" and pol["timeline_text"].endswith("2045")
    assert "Can this policy realistically achieve the target within the modelled horizon?" in ctx["suggested_questions"]
    assert "Would another policy perform better?" not in ctx["suggested_questions"]
    assert "alternatives" not in ctx and len(ctx["agents"]) == 6
    assert all(a["focus"] for a in ctx["agents"])


def test_analyze_endpoint_runs_the_debate_and_persists_it(client, saved, monkeypatch):
    use(monkeypatch)
    pid = saved[0]["id"]
    r = client.post(f"/api/agents/v2/{pid}/analyze", params={"topic": "What are this policy's impacts?"}).json()
    d = r["debate"]
    assert d["question"] == "What are this policy's impacts?" and d["policy"]["name"] == saved[0]["name"]
    assert d["round_1"] and d["round_2"] and d["evidence_validation"]["summary"]["total"] > 0 and d["synthesis"]["direct_answer"]["text"]
    assert len(d["round_1"]) == 6 and "comparison" not in d and "comparison" not in r
    msgs = r["agent_debate"]["messages"]
    assert [m["sequence"] for m in msgs] == list(range(len(msgs))) and msgs[-1]["agent_name"] == "Policy Synthesizer"
    assert all(0.0 <= m["confidence"] <= 1.0 and m["confidence"] != 0.8 for m in msgs)


def test_complete_agent_failure_returns_labelled_fallback(client, saved, monkeypatch):
    use(monkeypatch, fail_roles={a["name"] for a in A.AGENTS.values()}, fail_synth=True)
    r = client.post(f"/api/agents/v2/{saved[0]['id']}/analyze", params={"topic": "Is this policy affordable?"})
    assert r.status_code == 200
    assert r.json()["debate"]["ai"]["agents_responded"] == 0
    assert r.json()["debate"]["synthesis"]["generated_by"] == "data_only"


def test_debate_without_a_question_still_works(client, saved, monkeypatch):
    use(monkeypatch)
    r = client.post(f"/api/agents/v2/{saved[0]['id']}/analyze")
    assert r.status_code == 200
    assert r.json()["debate"]["question"] == A.DEFAULT_QUESTION


def test_existing_stateless_endpoint_still_works():
    from app.agents_v2 import run_agent_debate
    cand = {"name": "P", "strategy": "s", "allocations": [{"intervention_id": "forest_protection", "quantity": 1000, "cost_crore": 50, "unit": "hectares_protected"}],
            "total_cost_crore": 50, "feasible": True, "validation": {"issues": []}, "evaluation": {}}
    out = run_agent_debate(cand, run_simulation(cand["allocations"], 2025, 10, 2035), topic="t")
    assert len(out["messages"]) == 7 and "Aggregate agent confidence" not in out["synthesis"]["recommendation"]
