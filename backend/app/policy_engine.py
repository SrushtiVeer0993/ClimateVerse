"""
Policy generation & ranking engine.

Generates a set of candidate policy "mixes" (combinations of intervention
intensities), evaluates each with the simulation engine, computes cost/impact
metrics via transparent formulas, then ranks candidates using a weighted
multi-criteria score (a simplified stand-in for full OR-Tools constrained
optimization — documented in docs/FORMULAS.md).

This module is the single authoritative registry of interventions
ClimateVerse can actually model (INTERVENTION_PROFILES) and the only place
that turns "which interventions the user wants" into "how intense each one
should be" (allocate_intervention_intensities). Ollama (in copilot.py) is
responsible for understanding the user's natural-language request and
choosing WHICH interventions apply; it never invents the numeric intensity,
cost, or simulated impact — those are always computed here, deterministically,
from the intervention's registered cost model and the user's own stated
budget/target.
"""
import itertools
from typing import Dict, Any, List, Optional
from app.simulation import run_full_simulation, BASELINE, INTERVENTION_KEYS as SIMULATED_KEYS

# ---------------------------------------------------------------------------
# Intervention registry — the authoritative list of what ClimateVerse can
# actually simulate. Every intervention the Copilot (or any other caller)
# wants to use MUST resolve to one of these keys.
#
# Fields:
#   cost_per_pt   - crore required to raise this intervention's intensity by
#                   1 point (0-100 scale). This is the ONLY thing that turns a
#                   user's stated budget into an intensity — never Ollama.
#   jobs_per_pt   - jobs created (or lost, if negative) per intensity point.
#   difficulty    - 0-1 rough implementation-difficulty weight.
#   domain        - the policy area this intervention belongs to, used to
#                   match a structured goal ("plastic_waste", "industrial_water", ...)
#                   to a plausible intervention when Ollama's own choice needs
#                   a sanity check.
#   aliases       - alternative names/phrasings that should resolve to this
#                   key (see normalize_intervention_type below).
#   simulated_via - the key in app.simulation.INTERVENTION_KEYS whose formula
#                   actually models this intervention's physical effect. For
#                   the 14 natively-simulated interventions this is just
#                   themselves. For interventions that describe a specific
#                   real-world METHOD but reuse an existing modeled EFFECT
#                   (e.g. "paper bag replacement" has its own cost/jobs
#                   profile but produces the same simulated pollution effect
#                   as the existing plastic_ban lever, since the engine does
#                   not yet have a dedicated plastic-waste-volume formula),
#                   this points at the closest existing modeled lever. This
#                   is a documented modeling simplification, not a fabricated
#                   result — the simulation still runs and produces the
#                   number; it just reuses the nearest available formula.
# ---------------------------------------------------------------------------
INTERVENTION_PROFILES = {
    "tree_plantation":       {"cost_per_pt": 2.2, "jobs_per_pt": 45, "difficulty": 0.2,
                               "domain": "green_cover", "aliases": ["afforestation", "tree_planting"],
                               "simulated_via": "tree_plantation"},
    "solar_expansion":       {"cost_per_pt": 6.5, "jobs_per_pt": 60, "difficulty": 0.4,
                               "domain": "energy", "aliases": ["solar_energy", "solar_power"],
                               "simulated_via": "solar_expansion"},
    "ev_adoption":           {"cost_per_pt": 5.0, "jobs_per_pt": 35, "difficulty": 0.45,
                               "domain": "transport", "aliases": ["electric_vehicles", "ev_incentives"],
                               "simulated_via": "ev_adoption"},
    "carbon_tax":            {"cost_per_pt": 0.5, "jobs_per_pt": -5, "difficulty": 0.6,
                               "domain": "fiscal_policy", "aliases": ["carbon_pricing", "emissions_tax"],
                               "simulated_via": "carbon_tax"},
    "plastic_ban":           {"cost_per_pt": 0.8, "jobs_per_pt": 8,  "difficulty": 0.3,
                               "domain": "plastic_waste", "aliases": ["single_use_plastic_ban", "plastic_bag_ban"],
                               "simulated_via": "plastic_ban"},
    "rainwater_harvesting":  {"cost_per_pt": 1.5, "jobs_per_pt": 20, "difficulty": 0.25,
                               "domain": "water", "aliases": ["rainwater_collection"],
                               "simulated_via": "rainwater_harvesting"},
    "smart_irrigation":      {"cost_per_pt": 1.8, "jobs_per_pt": 15, "difficulty": 0.3,
                               "domain": "water", "aliases": ["drip_irrigation", "irrigation_efficiency"],
                               "simulated_via": "smart_irrigation"},
    "green_buildings":       {"cost_per_pt": 4.0, "jobs_per_pt": 40, "difficulty": 0.5,
                               "domain": "construction", "aliases": ["green_construction", "energy_efficient_buildings"],
                               "simulated_via": "green_buildings"},
    "public_transport":      {"cost_per_pt": 5.5, "jobs_per_pt": 55, "difficulty": 0.45,
                               "domain": "transport", "aliases": ["bus_rapid_transit", "transit_expansion"],
                               "simulated_via": "public_transport"},
    "smart_grid":            {"cost_per_pt": 3.8, "jobs_per_pt": 25, "difficulty": 0.5,
                               "domain": "energy", "aliases": ["grid_modernization"],
                               "simulated_via": "smart_grid"},
    "industrial_upgrades":   {"cost_per_pt": 6.0, "jobs_per_pt": 18, "difficulty": 0.65,
                               "domain": "industry", "aliases": ["industrial_efficiency", "factory_upgrades"],
                               "simulated_via": "industrial_upgrades"},
    "wind_energy":           {"cost_per_pt": 5.8, "jobs_per_pt": 28, "difficulty": 0.55,
                               "domain": "energy", "aliases": ["wind_power"],
                               "simulated_via": "wind_energy"},
    "battery_storage":       {"cost_per_pt": 4.5, "jobs_per_pt": 22, "difficulty": 0.5,
                               "domain": "energy", "aliases": ["grid_storage"],
                               "simulated_via": "battery_storage"},
    "metro_expansion":       {"cost_per_pt": 9.0, "jobs_per_pt": 70, "difficulty": 0.7,
                               "domain": "transport", "aliases": ["metro_rail", "rail_expansion"],
                               "simulated_via": "metro_expansion"},

    # --- Interventions with their own cost/jobs profile that reuse an
    # existing simulated effect (see "simulated_via" note above). Added to
    # support specific real-world methods the user may name, without
    # duplicating simulation formulas that don't exist yet.
    "plastic_bag_replacement": {"cost_per_pt": 0.6, "jobs_per_pt": 12, "difficulty": 0.25,
                                 "domain": "plastic_waste",
                                 "aliases": ["paper_bag_replacement", "paper_bags", "cloth_bag_replacement"],
                                 "simulated_via": "plastic_ban"},
    "water_recycling":       {"cost_per_pt": 2.6, "jobs_per_pt": 18, "difficulty": 0.4,
                               "domain": "industrial_water",
                               "aliases": ["wastewater_recycling", "industrial_water_recycling", "water_reuse"],
                               "simulated_via": "rainwater_harvesting"},
    "waste_management":      {"cost_per_pt": 1.2, "jobs_per_pt": 25, "difficulty": 0.3,
                               "domain": "solid_waste",
                               "aliases": ["waste_segregation", "solid_waste_management", "recycling_program"],
                               "simulated_via": "plastic_ban"},
}

# Domains that don't (yet) have any registered intervention, used to give an
# honest "not supported" answer instead of silently picking something close.
KNOWN_DOMAINS = sorted({p["domain"] for p in INTERVENTION_PROFILES.values()})


def normalize_intervention_type(raw_type: str) -> Optional[str]:
    """
    Resolves a natural-language intervention name/type (as extracted by
    Ollama, or typed directly) to a canonical INTERVENTION_PROFILES key.

    Returns None if nothing in the registry matches — callers MUST treat
    that as "not supported" and avoid fabricating an intensity for it,
    rather than guessing.
    """
    if not raw_type:
        return None
    key = raw_type.strip().lower().replace(" ", "_").replace("-", "_")

    if key in INTERVENTION_PROFILES:
        return key

    for name, profile in INTERVENTION_PROFILES.items():
        if key in profile.get("aliases", []):
            return name

    # Last-resort substring match (handles minor phrasing drift such as a
    # trailing/leading word Ollama added) — still only ever matches against
    # the registered keys/aliases, never invents a new one.
    for name, profile in INTERVENTION_PROFILES.items():
        candidates = [name] + profile.get("aliases", [])
        for candidate in candidates:
            if candidate in key or key in candidate:
                return name

    return None


def translate_to_simulation_keys(interventions: Dict[str, float]) -> Dict[str, float]:
    """
    Converts a dict keyed by registry names (which may include methods like
    "plastic_bag_replacement" that don't have their own simulation formula)
    into a dict keyed only by app.simulation.INTERVENTION_KEYS, so
    run_full_simulation always receives keys it actually knows how to model.
    When two registry entries map to the same simulated lever, the stronger
    (max) intensity wins rather than silently double- or under-counting.
    """
    translated: Dict[str, float] = {}
    for name, intensity in interventions.items():
        profile = INTERVENTION_PROFILES.get(name)
        sim_key = profile["simulated_via"] if profile else (name if name in SIMULATED_KEYS else None)
        if not sim_key:
            continue
        translated[sim_key] = max(translated.get(sim_key, 0), intensity)
    return translated


def allocate_intervention_intensities(
    intervention_keys: List[str],
    budget_crore: Optional[float] = None,
    target_pct: Optional[float] = None,
    priorities: Optional[Dict[str, str]] = None,
) -> Dict[str, float]:
    """
    The deterministic engine step that decides HOW INTENSE each requested
    intervention should be. This is the piece that must never be delegated
    to Ollama: intensity is a modeling/allocation decision, derived only
    from the intervention's registered cost model and the user's own stated
    numbers — never invented.

    - intervention_keys: canonical registry keys the user actually asked for
      (already validated via normalize_intervention_type).
    - budget_crore: if the user gave a budget, it's split across the
      requested interventions (weighted by priority) and converted to an
      intensity via each intervention's cost_per_pt. A higher budget always
      produces a higher (or equal, once capped at 100) intensity for the
      same intervention — there is no per-budget hardcoded policy.
    - target_pct: if the user gave a target %, and no budget was given, it
      scales the default intensity. If the user asked for something with no
      numeric target ("reduce as much as possible"), this is None and the
      allocator instead pushes intensity as high as the budget allows — i.e.
      target_pct=None is treated as an optimization objective, not a
      missing/invented number.
    - priorities: optional key -> "high"/"medium"/"low" weighting, used only
      to split a shared budget across multiple requested interventions.
    """
    if not intervention_keys:
        return {}

    weight_map = {"high": 3.0, "medium": 2.0, "low": 1.0}
    priorities = priorities or {}
    weights = {k: weight_map.get(priorities.get(k, "medium"), 2.0) for k in intervention_keys}
    total_weight = sum(weights.values()) or 1.0

    intensities: Dict[str, float] = {}

    if budget_crore and budget_crore > 0:
        for k in intervention_keys:
            profile = INTERVENTION_PROFILES.get(k)
            cost_per_pt = profile["cost_per_pt"] if profile else 5.0
            share_crore = budget_crore * (weights[k] / total_weight)
            intensity = share_crore / cost_per_pt if cost_per_pt else 0
            intensities[k] = round(max(5.0, min(100.0, intensity)), 1)
        return intensities

    # No budget stated: fall back to a target-scaled default so the
    # candidate is still buildable, but this is clearly weaker than a
    # budget-constrained allocation and should be treated as a rough
    # starting point rather than a costed plan.
    base = 55.0
    if target_pct:
        base = max(35.0, min(85.0, 35.0 + (target_pct / 100.0) * 50.0))

    ordered = sorted(intervention_keys, key=lambda k: weights[k], reverse=True)
    for i, k in enumerate(ordered):
        intensities[k] = round(max(20.0, base - i * 6), 1)

    return intensities


def describe_custom_policy(interventions: Dict[str, float], target_pct: float = None,
                            budget_crore: float = None, goal_label: str = None) -> str:
    """
    Builds a plain-language "Target / Method / Budget" summary for a
    dynamically-generated custom policy, for display in the frontend.
    """
    methods = ", ".join(
        k.replace("_", " ").title()
        for k in sorted(interventions, key=interventions.get, reverse=True)[:3]
    ) or "no specific method"

    parts = []
    if goal_label:
        parts.append(goal_label)
    parts.append(f"Method: {methods}")
    if target_pct:
        parts.append(f"Target: {target_pct:.0f}%")
    if budget_crore:
        parts.append(f"Budget: ₹{budget_crore:,.0f} crore")

    return " — ".join(parts) if goal_label else "Custom Policy — " + " | ".join(parts)


POLICY_TEMPLATES = [
    {"name": "Solar + EV + Metro + Trees", "mix": {
        "solar_expansion": 70, "ev_adoption": 65, "metro_expansion": 50, "tree_plantation": 60}},
    {"name": "Public Transport + Carbon Tax", "mix": {
        "public_transport": 75, "carbon_tax": 60, "smart_grid": 30}},
    {"name": "Solar + Green Buildings + EV", "mix": {
        "solar_expansion": 65, "green_buildings": 55, "ev_adoption": 50}},
    {"name": "Tree Plantation + Smart Irrigation", "mix": {
        "tree_plantation": 80, "smart_irrigation": 55, "rainwater_harvesting": 50}},
    {"name": "Mixed Strategy (Balanced)", "mix": {
        "solar_expansion": 45, "ev_adoption": 40, "tree_plantation": 45, "public_transport": 40,
        "rainwater_harvesting": 35, "green_buildings": 30}},
    {"name": "Aggressive Decarbonization", "mix": {
        "solar_expansion": 85, "wind_energy": 60, "ev_adoption": 80, "metro_expansion": 70,
        "industrial_upgrades": 65, "carbon_tax": 70}},
    {"name": "Water & Resilience Focus", "mix": {
        "rainwater_harvesting": 75, "smart_irrigation": 70, "tree_plantation": 65,
        "battery_storage": 30}},
    {"name": "Low-Cost Quick Wins", "mix": {
        "plastic_ban": 80, "carbon_tax": 50, "smart_irrigation": 40, "tree_plantation": 40}},
    {"name": "Industrial Transition", "mix": {
        "industrial_upgrades": 80, "smart_grid": 60, "battery_storage": 45, "carbon_tax": 40}},
    {"name": "Transit-Oriented Development", "mix": {
        "metro_expansion": 80, "public_transport": 70, "green_buildings": 50, "ev_adoption": 40}},
]


def evaluate_policy(name: str, interventions: Dict[str, float], start_year: int,
                     end_year: int, budget_crore: float) -> Dict[str, Any]:
    # `interventions` is keyed by registry names (which may include specific
    # methods like "plastic_bag_replacement" that don't have their own
    # simulation formula). Translate to the underlying simulated levers
    # before running the deterministic engine; cost/jobs/difficulty still
    # come from the ORIGINAL registry entries so the specific method the
    # user chose is reflected in the numbers that differ by method.
    sim_interventions = translate_to_simulation_keys(interventions)
    sim = run_full_simulation(start_year, end_year, sim_interventions)
    first, last = sim[0], sim[-1]

    cost = sum(INTERVENTION_PROFILES[k]["cost_per_pt"] * v for k, v in interventions.items()
               if k in INTERVENTION_PROFILES)
    jobs = sum(INTERVENTION_PROFILES[k]["jobs_per_pt"] * v for k, v in interventions.items()
               if k in INTERVENTION_PROFILES)
    difficulty = 100 * (sum(INTERVENTION_PROFILES[k]["difficulty"] * v for k, v in interventions.items()
                             if k in INTERVENTION_PROFILES) / max(1, sum(interventions.values())))

    co2_reduction_pct = max(0, (BASELINE["co2_mt"] - last["co2_mt"]) / BASELINE["co2_mt"] * 100)
    aqi_impact = BASELINE["aqi"] - last["aqi"]
    water_impact_pct = last["water_availability_pct"] - BASELINE["water_availability_pct"]
    gdp_gain = last["gdp_billion_usd"] - first["gdp_billion_usd"]
    roi_pct = (gdp_gain * 1000 * 83 / max(1, cost)) if cost > 0 else 0  # rough demo ROI in %
    renewable_pct = last["renewable_pct"]
    green_cover_pct = last["green_cover_pct"]
    citizen_acceptance = max(30, 95 - difficulty * 0.5)
    disaster_resilience = min(100, (green_cover_pct / 40 * 50) + (last["water_availability_pct"] / 100 * 50))

    over_budget = cost > budget_crore

    return {
        "name": name,
        "description": f"{name}: a policy mix combining {', '.join(k.replace('_',' ') for k in interventions)}.",
        "interventions": interventions,
        "cost_crore": round(cost, 1),
        "co2_reduction_pct": round(co2_reduction_pct, 1),
        "aqi_impact": round(aqi_impact, 1),
        "water_impact_pct": round(water_impact_pct, 1),
        "jobs_created": int(max(0, jobs)),
        "gdp_impact_pct": round((gdp_gain / first["gdp_billion_usd"]) * 100, 2),
        "roi_pct": round(min(400, roi_pct), 1),
        "renewable_pct": round(renewable_pct, 1),
        "green_cover_pct": round(green_cover_pct, 1),
        "citizen_acceptance": round(citizen_acceptance, 1),
        "implementation_difficulty": round(difficulty, 1),
        "disaster_resilience": round(disaster_resilience, 1),
        "over_budget": over_budget,
        "simulation_preview": [{"year": s["year"], "co2_mt": s["co2_mt"], "aqi": s["aqi"]}
                                for s in sim[::5]],
    }


def score_policy(p: Dict[str, Any], priority: str = "balanced") -> float:
    weights = {
        "balanced": {"co2": 0.25, "aqi": 0.15, "jobs": 0.15, "roi": 0.15, "acceptance": 0.15, "cost": 0.15},
        "cost": {"co2": 0.15, "aqi": 0.1, "jobs": 0.1, "roi": 0.15, "acceptance": 0.1, "cost": 0.4},
        "co2": {"co2": 0.5, "aqi": 0.2, "jobs": 0.05, "roi": 0.1, "acceptance": 0.05, "cost": 0.1},
        "jobs": {"co2": 0.15, "aqi": 0.1, "jobs": 0.45, "roi": 0.1, "acceptance": 0.1, "cost": 0.1},
    }.get(priority, None) or {"co2": 0.25, "aqi": 0.15, "jobs": 0.15, "roi": 0.15, "acceptance": 0.15, "cost": 0.15}

    cost_score = max(0, 100 - p["cost_crore"] / 15)  # cheaper = higher score
    score = (
        weights["co2"] * p["co2_reduction_pct"]
        + weights["aqi"] * min(100, p["aqi_impact"])
        + weights["jobs"] * min(100, p["jobs_created"] / 100)
        + weights["roi"] * min(100, p["roi_pct"])
        + weights["acceptance"] * p["citizen_acceptance"]
        + weights["cost"] * cost_score
    )
    if p["over_budget"]:
        score *= 0.8
    return round(score, 2)


def generate_policies(
    start_year: int,
    end_year: int,
    budget_crore: float,
    count: int = 5,
    priority: str = "balanced",
    prompt_interventions: Dict[str, float] = None,
    prompt_label: str = None,
    prompt_description: str = None,
    target_pct: float = None,
) -> List[Dict[str, Any]]:
    """
    Generates and ranks candidate policies. If `prompt_interventions` is supplied
    (derived from the user's own free-text prompt — via Ollama's structured
    requirement when available, or the deterministic keyword fallback
    otherwise), a custom candidate is built directly from it at runtime (it
    does NOT need to exist in POLICY_TEMPLATES) and is always included
    alongside the standard template mixes, so at least one — often the
    top-ranked — policy is a direct, traceable product of what the user
    asked for. `prompt_description` lets the caller supply an explicit
    Target/Method/Budget summary instead of the generic one built here.
    """
    prompt_candidate = None

    if prompt_interventions:
        label = prompt_label or "Your Prompt-Tailored Strategy"
        evaluated = evaluate_policy(label, prompt_interventions, start_year, end_year, budget_crore)
        evaluated["description"] = prompt_description or (
            f"{label}: generated directly from your prompt, emphasizing "
            f"{', '.join(k.replace('_', ' ') for k in sorted(prompt_interventions, key=prompt_interventions.get, reverse=True)[:4])}."
        )
        evaluated["from_prompt"] = True
        prompt_candidate = evaluated

    template_candidates = []
    for template in POLICY_TEMPLATES:
        evaluated = evaluate_policy(template["name"], template["mix"], start_year, end_year, budget_crore)
        evaluated["from_prompt"] = False
        template_candidates.append(evaluated)

    all_candidates = ([prompt_candidate] if prompt_candidate else []) + template_candidates
    for c in all_candidates:
        c["score"] = score_policy(c, priority)

    template_candidates.sort(key=lambda c: c["score"], reverse=True)

    # The prompt-tailored candidate is the one directly traceable to what the
    # user actually asked for, so it's always kept in the returned list even
    # if its multi-criteria score would otherwise place it outside the
    # requested `count` — otherwise a user could ask for something specific
    # and see only generic templates with no connection to their goal.
    limit = max(count, 5)
    if prompt_candidate:
        result = [prompt_candidate] + template_candidates[:limit - 1]
    else:
        result = template_candidates[:limit]

    result.sort(key=lambda c: c["score"], reverse=True)
    for i, c in enumerate(result):
        c["rank"] = i + 1

    return result
