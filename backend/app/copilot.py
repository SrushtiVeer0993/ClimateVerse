import datetime
import json
import logging
import math
import re
import time
from typing import Any, Dict, List, Optional

from app.policy_engine import (
    INTERVENTION_PROFILES,
    normalize_intervention_type,
    allocate_intervention_intensities,
)

from app.climate_knowledge import (
    CLIMATE_DOMAINS,
    is_valid_domain,
    INDICATOR_REGISTRY,
    BASELINE,
    is_valid_indicator,
    normalize_target_direction,
    target_unit_compatible,
    indicator_unit_family,
    INTERVENTION_REGISTRY,
    normalize_intervention_id as normalize_new_intervention_id,
)


logger = logging.getLogger(__name__)


# ============================================================
# AVAILABLE INTERVENTIONS
# ============================================================

AVAILABLE_INTERVENTIONS = list(
    INTERVENTION_PROFILES.keys()
)

# New (Phase 3) climate-domain-aware vocabulary, used to build the
# generalized "structured_requirement" alongside the legacy fields
# above. Kept separate so the legacy Policy Engine / frontend (not yet
# refactored — see Phase 5/14) continue to work unchanged.
AVAILABLE_DOMAINS = list(CLIMATE_DOMAINS.keys())
AVAILABLE_INDICATORS = list(INDICATOR_REGISTRY.keys())
AVAILABLE_NEW_INTERVENTIONS = list(INTERVENTION_REGISTRY.keys())

# Best-effort compatibility map from the OLD 0-100-intensity
# intervention keys to the NEW real-unit intervention registry, used
# only so the deterministic keyword fallback (which still resolves
# against the old registry) can also populate structured_requirement
# during the migration. Entries with no reasonable analog map to None
# and are reported as unsupported by the new registry rather than
# silently guessed.
OLD_TO_NEW_INTERVENTION = {
    "tree_plantation": "reforestation",
    "solar_expansion": "solar_expansion",
    "wind_energy": "wind_energy",
    "ev_adoption": "ev_adoption",
    "public_transport": "public_transport",
    "metro_expansion": "metro_expansion",
    "rainwater_harvesting": "rainwater_harvesting",
    "water_recycling": "wastewater_recycling",
    "smart_irrigation": "smart_irrigation",
    "plastic_ban": "waste_segregation",
    "plastic_bag_replacement": "waste_segregation",
    "waste_management": "recycling",
    "green_buildings": "cool_roofs",
    "industrial_upgrades": None,
    "smart_grid": "battery_storage",
    "battery_storage": "battery_storage",
    "carbon_tax": None,
}

# Deterministic keyword -> (domain, indicator) fallback used when
# Ollama is unavailable, so the fallback path can still produce a
# domain/indicator instead of defaulting everything to CO2.
KEYWORD_TO_DOMAIN_INDICATOR = {
    "carbon": ("carbon_emissions", "co2_mt"),
    "co2": ("carbon_emissions", "co2_mt"),
    "emission": ("carbon_emissions", "co2_mt"),
    "emissions": ("carbon_emissions", "co2_mt"),
    "pollution": ("air_quality", "aqi"),
    "air pollution": ("air_quality", "aqi"),
    "aqi": ("air_quality", "aqi"),
    # More specific forest-related terms are listed before the
    # generic ones below — _fallback_structured_requirement checks
    # this map in definition order, not `detected` order, precisely
    # so "deforestation" wins over the "forestation" substring it
    # contains.
    "forest cover": ("forestry", "forest_cover_pct"),
    "tree cover": ("forestry", "forest_cover_pct"),
    "increase forest": ("forestry", "forest_cover_pct"),
    "deforestation": ("forestry", "forest_loss_ha"),
    "forest loss": ("forestry", "forest_loss_ha"),
    "tree": ("forestry", "forest_cover_pct"),
    "trees": ("forestry", "forest_cover_pct"),
    "forest": ("forestry", "forest_loss_ha"),
    "forestation": ("forestry", "forest_cover_pct"),
    "afforestation": ("forestry", "forest_cover_pct"),
    "green cover": ("forestry", "forest_cover_pct"),
    "solar": ("renewable_energy", "renewable_pct"),
    "solar energy": ("renewable_energy", "renewable_pct"),
    "renewable": ("renewable_energy", "renewable_pct"),
    "renewables": ("renewable_energy", "renewable_pct"),
    "wind": ("renewable_energy", "renewable_pct"),
    "wind energy": ("renewable_energy", "renewable_pct"),
    "ev": ("sustainable_transport", "transport_emissions"),
    "electric vehicle": ("sustainable_transport", "transport_emissions"),
    "electric vehicles": ("sustainable_transport", "transport_emissions"),
    "transport": ("sustainable_transport", "transport_emissions"),
    "public transport": ("sustainable_transport", "transport_emissions"),
    "traffic": ("sustainable_transport", "transport_emissions"),
    "metro": ("sustainable_transport", "transport_emissions"),
    "rail": ("sustainable_transport", "transport_emissions"),
    "water": ("water_security", "water_availability_pct"),
    "drought": ("water_security", "drought_risk"),
    "groundwater": ("water_security", "groundwater_level"),
    "rainwater": ("water_security", "water_availability_pct"),
    "irrigation": ("water_security", "water_availability_pct"),
    "wastewater": ("water_security", "water_availability_pct"),
    "water recycling": ("water_security", "water_availability_pct"),
    "water reuse": ("water_security", "water_availability_pct"),
    "waste": ("waste_management", "waste_tonnes"),
    "recycling": ("waste_management", "waste_tonnes"),
    "recycle": ("waste_management", "waste_tonnes"),
    "waste management": ("waste_management", "waste_tonnes"),
    "heat": ("urban_heat", "temperature_c"),
    "urban heat": ("urban_heat", "temperature_c"),
    "temperature": ("urban_heat", "temperature_c"),
    "biodiversity": ("biodiversity", "biodiversity_index"),
    "flood": ("disaster_risk", "flood_risk"),
    "flooding": ("disaster_risk", "flood_risk"),
}

# Keywords that map directly onto the NEW intervention registry even
# though the OLD registry (KEYWORD_INTERVENTION_MAP above) has no
# equivalent — covers domains the legacy simulation engine never
# supported (urban heat, biodiversity, disaster risk), so the
# deterministic fallback doesn't wrongly report these as "ambiguous"
# just because the old numeric engine can't simulate them yet.
KEYWORD_TO_NEW_INTERVENTIONS = {
    # Explicit intervention phrases only. Goal/topic words ("heat",
    # "flood", "drought", "biodiversity", ...) are deliberately NOT here:
    # they identify the domain/indicator (KEYWORD_TO_DOMAIN_INDICATOR),
    # they do not mean the user asked for a specific intervention.
    "forest protection": ["forest_protection"],
    "protect forest": ["forest_protection"],
    "forest conservation": ["forest_protection"],
    "afforestation": ["reforestation"],
    "reforestation": ["reforestation"],
    "forest fire": ["forest_fire_prevention"],
    "cool roof": ["cool_roofs"],
    "cool roofs": ["cool_roofs"],
    "reflective roof": ["cool_roofs"],
    "urban tree": ["urban_tree_planting"],
    "urban trees": ["urban_tree_planting"],
    "street trees": ["urban_tree_planting"],
    "habitat restoration": ["habitat_restoration"],
    "wetland restoration": ["habitat_restoration"],
    "protected area": ["protected_areas"],
    "protected areas": ["protected_areas"],
    "flood management": ["flood_management"],
    "flood control": ["flood_management"],
    "heat action plan": ["heat_action_plan"],
    "cooling center": ["heat_action_plan"],
    "cooling centers": ["heat_action_plan"],
}

# Legacy keywords that name a GOAL/topic rather than an intervention.
# The legacy KEYWORD_INTERVENTION_MAP maps these to "suggested"
# interventions (fine for the legacy suggestion chips), but for the
# structured requirement they must NOT count as interventions the user
# requested — otherwise "reduce CO2 by 30%" would claim the user asked
# for solar + EV + public transport. "forestation" only ever appears as
# a substring of de/af/reforestation, never on its own.
GOAL_ONLY_KEYWORDS = {
    "carbon", "co2", "emission", "emissions", "pollution", "air pollution",
    "aqi", "forest", "forestation", "green cover", "renewable", "renewables",
    "transport", "traffic", "water", "drought", "groundwater", "waste",
    "jobs", "employment", "industry", "industrial", "factory", "factories",
    "building", "buildings", "construction",
}


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def build_structured_requirement(
    intent: str,
    domain: Optional[str],
    indicator: Optional[str],
    goal_action: Optional[str],
    target_value: Optional[float],
    target_unit: Optional[str],
    budget_value: Optional[float],
    budget_currency: Optional[str],
    budget_unit: Optional[str],
    deadline: Optional[int],
    requested_interventions: List[str],
    constraints: List[str],
    location: Optional[str],
    missing_information: List[str],
    unsupported_requests: Optional[List[str]] = None,
    target_direction: Optional[str] = None,
    target_unit_label: Optional[str] = None,
    baseline_value: Optional[float] = None,
    baseline_unit_label: Optional[str] = None,
    desired_change_value: Optional[float] = None,
    desired_change_unit_label: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Build the generalized, registry-validated climate requirement
    (spec section 9 / 10). Domain and indicator are cross-checked
    against the same registry so they can never disagree; an
    indicator's own home domain wins if the two are inconsistent.

    goal.target_value / target_unit / target_direction always travel
    together (percent => decrease|increase, absolute => below|above|
    at_most|at_least). goal.baseline_value is the registry baseline for
    the indicator (a documented demo baseline, not a measurement).
    """

    if indicator and not is_valid_indicator(indicator):
        indicator = None

    if domain and not is_valid_domain(domain):
        domain = None

    if indicator and not domain:
        domain = INDICATOR_REGISTRY[indicator]["domain"]
    elif indicator and domain and INDICATOR_REGISTRY[indicator]["domain"] != domain:
        # The indicator's registered domain is authoritative.
        domain = INDICATOR_REGISTRY[indicator]["domain"]

    if goal_action not in {"reduce", "increase", "improve"}:
        goal_action = None

    if target_value is None or target_unit == "percent":
        target_value = None
        target_unit = None
        target_direction = None
        target_unit_label = None
    else:
        if target_unit not in {"percent", "absolute"}:
            target_unit = "absolute"
        if not target_unit_label and indicator in INDICATOR_REGISTRY:
            target_unit_label = INDICATOR_REGISTRY[indicator]["unit"]
        target_direction = normalize_target_direction(
            target_direction, target_unit, indicator, goal_action
        )

    baseline = BASELINE.get(indicator or "")
    baseline_source = "user_provided" if baseline_value is not None else None
    if baseline_value is None and baseline:
        baseline_value = baseline["value"]
        baseline_source = "model_assumption"
    elif baseline_value is not None and indicator and not target_unit_compatible(indicator, baseline_unit_label):
        baseline_value = None
        baseline_source = None

    resolved_new: List[str] = []
    for raw in requested_interventions:
        canonical = normalize_new_intervention_id(raw)
        if canonical and canonical not in resolved_new:
            resolved_new.append(canonical)

    return {
        "intent_type": (
            "climate_policy_request" if intent == "climate_planning" else intent
        ),
        "domain": domain,
        "goal": {
            "action": goal_action,
            "indicator": indicator,
            "target_value": target_value,
            "target_unit": target_unit,
            "target_direction": target_direction,
            "target_unit_label": target_unit_label,
            "baseline_value": baseline_value,
            "baseline_source": baseline_source,
            "desired_change_value": desired_change_value,
            "desired_change_unit_label": desired_change_unit_label,
        },
        "budget": (
            {
                "value": budget_value,
                "currency": budget_currency or "INR",
                "unit": budget_unit or "crore",
            }
            if budget_value is not None
            else None
        ),
        "deadline": deadline,
        "requested_interventions": resolved_new,
        "unsupported_requests": list(unsupported_requests or []),
        "constraints": constraints,
        "location": location,
        "missing_information": missing_information,
    }


# ============================================================
# KEYWORD → INTERVENTION FALLBACK MAP
# ============================================================

KEYWORD_INTERVENTION_MAP = {

    # --------------------------------------------------------
    # Carbon / emissions
    # --------------------------------------------------------

    "carbon": [
        "solar_expansion",
        "ev_adoption",
        "tree_plantation",
    ],

    "co2": [
        "solar_expansion",
        "ev_adoption",
        "tree_plantation",
    ],

    "emission": [
        "solar_expansion",
        "ev_adoption",
        "public_transport",
    ],

    "emissions": [
        "solar_expansion",
        "ev_adoption",
        "public_transport",
    ],

    # --------------------------------------------------------
    # Air pollution
    # --------------------------------------------------------

    "pollution": [
        "ev_adoption",
        "public_transport",
        "industrial_upgrades",
    ],

    "air pollution": [
        "ev_adoption",
        "public_transport",
        "industrial_upgrades",
    ],

    "aqi": [
        "ev_adoption",
        "public_transport",
        "industrial_upgrades",
    ],

    # --------------------------------------------------------
    # Forest / green cover
    # --------------------------------------------------------

    "tree": [
        "tree_plantation",
    ],

    "trees": [
        "tree_plantation",
    ],

    "forest": [
        "tree_plantation",
    ],

    "forestation": [
        "tree_plantation",
    ],

    "afforestation": [
        "tree_plantation",
    ],

    "green cover": [
        "tree_plantation",
    ],

    # --------------------------------------------------------
    # Solar / renewable energy
    # --------------------------------------------------------

    "solar": [
        "solar_expansion",
    ],

    "solar energy": [
        "solar_expansion",
    ],

    "renewable": [
        "solar_expansion",
        "wind_energy",
    ],

    "renewables": [
        "solar_expansion",
        "wind_energy",
    ],

    "wind": [
        "wind_energy",
    ],

    "wind energy": [
        "wind_energy",
    ],

    # --------------------------------------------------------
    # EV / transport
    # --------------------------------------------------------

    "ev": [
        "ev_adoption",
    ],

    "electric vehicle": [
        "ev_adoption",
    ],

    "electric vehicles": [
        "ev_adoption",
    ],

    "transport": [
        "public_transport",
    ],

    "public transport": [
        "public_transport",
    ],

    "traffic": [
        "public_transport",
        "metro_expansion",
    ],

    "metro": [
        "metro_expansion",
    ],

    "rail": [
        "metro_expansion",
    ],

    # --------------------------------------------------------
    # Water
    # --------------------------------------------------------

    "water": [
        "rainwater_harvesting",
        "water_recycling",
    ],

    "drought": [
        "rainwater_harvesting",
        "smart_irrigation",
    ],

    "groundwater": [
        "rainwater_harvesting",
    ],

    "rainwater": [
        "rainwater_harvesting",
    ],

    "irrigation": [
        "smart_irrigation",
    ],

    "wastewater": [
        "water_recycling",
    ],

    "water recycling": [
        "water_recycling",
    ],

    "water reuse": [
        "water_recycling",
    ],

    # --------------------------------------------------------
    # Plastic
    # --------------------------------------------------------

    "plastic": [
        "plastic_ban",
    ],

    "plastic ban": [
        "plastic_ban",
    ],

    "single use plastic": [
        "plastic_ban",
    ],

    "paper bag": [
        "plastic_bag_replacement",
    ],

    "paper bags": [
        "plastic_bag_replacement",
    ],

    "cloth bag": [
        "plastic_bag_replacement",
    ],

    # --------------------------------------------------------
    # Waste
    # --------------------------------------------------------

    "waste": [
        "waste_management",
    ],

    "recycling": [
        "waste_management",
    ],

    "recycle": [
        "waste_management",
    ],

    "waste management": [
        "waste_management",
    ],

    # --------------------------------------------------------
    # Buildings
    # --------------------------------------------------------

    "building": [
        "green_buildings",
    ],

    "buildings": [
        "green_buildings",
    ],

    "construction": [
        "green_buildings",
    ],

    "green building": [
        "green_buildings",
    ],

    # --------------------------------------------------------
    # Industry
    # --------------------------------------------------------

    "industry": [
        "industrial_upgrades",
    ],

    "industrial": [
        "industrial_upgrades",
    ],

    "factory": [
        "industrial_upgrades",
    ],

    "factories": [
        "industrial_upgrades",
    ],

    # --------------------------------------------------------
    # Grid / storage
    # --------------------------------------------------------

    "grid": [
        "smart_grid",
    ],

    "smart grid": [
        "smart_grid",
    ],

    "battery": [
        "battery_storage",
    ],

    "storage": [
        "battery_storage",
    ],

    # --------------------------------------------------------
    # Fiscal policy
    # --------------------------------------------------------

    "carbon tax": [
        "carbon_tax",
    ],

    "tax": [
        "carbon_tax",
    ],

    # --------------------------------------------------------
    # Employment
    # --------------------------------------------------------

    "jobs": [
        "solar_expansion",
        "public_transport",
        "metro_expansion",
    ],

    "employment": [
        "solar_expansion",
        "public_transport",
        "metro_expansion",
    ],
}


# ============================================================
# CITY EXTRACTION
# ============================================================

CITY_ALIASES = {
    "pune": "Pune",
    "mumbai": "Mumbai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "bangalore": "Bangalore",
    "bengaluru": "Bangalore",
    "chennai": "Chennai",
    "hyderabad": "Hyderabad",
    "kolkata": "Kolkata",
}


# ============================================================
# EXPLICIT FACT EXTRACTION
# ============================================================

# ------------------------------------------------------------
# Deterministic target / deadline / budget extraction helpers
# ------------------------------------------------------------

_NUM = r"(\d+(?:\.\d+)?)"
_TIME_UNIT_AFTER = r"(?!\s*(?:years?|yrs?|months?|days?)\b)"
_UNIT_LABEL = (
    r"(?:\s*(%|percent\b|mt(?:\s*(?:/|per)\s*(?:year|yr|annum))?|"
    r"million\s+tonnes?(?:\s*/\s*(?:year|yr))?|tonnes?(?:\s*/\s*(?:year|yr))?|"
    r"gwh(?:\s*/\s*(?:year|yr))?|hectares?(?:\s*/\s*(?:year|yr))?|mw\b|gw\b|kw\b|µg|ug/m3|°\s*c\b|degrees?\b))?"
)

_REDUCE_VERBS = (
    r"(?:reduc\w*|decreas\w*|cut\w*|lower\w*|drop\w*|slash\w*|"
    r"curb\w*|shrink\w*|minimi[sz]\w*)"
)
_INCREASE_VERBS = (
    r"(?:increas\w*|rais\w*|boost\w*|grow\w*|improv\w*|expand\w*|"
    r"scal\w*|rais\w*)"
)


def _normalise_text(text: str) -> str:
    lower = text.lower()
    lower = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", lower)      # 2,500 -> 2500
    lower = re.sub(r"per\s*cent\b", "percent", lower)
    return lower


def _unit_label(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    raw = re.sub(r"\s+", " ", raw.strip().lower())
    if raw in ("%", "percent"):
        return "%"
    if raw.startswith("mt") or raw.startswith("million"):
        return "million tonnes/year" if "year" in raw or "yr" in raw else "million tonnes"
    if raw.startswith("tonne"):
        return "tonnes/year" if "year" in raw or "yr" in raw else "tonnes"
    if raw.startswith("gwh"):
        return "GWh/year" if "year" in raw or "yr" in raw else "GWh"
    if raw.startswith("hectare"):
        return "hectares/year" if "year" in raw or "yr" in raw else "hectares"
    if raw.startswith("°") or raw.startswith("degree"):
        return "°c"
    if raw in ("mw", "gw", "kw"):
        return raw
    if raw in ("µg", "ug/m3"):
        return "µg/m3"
    return raw


def _extract_goal_action(lower: str) -> Optional[str]:
    """The verb the user actually used. 'reduce' wins ties (most climate goals)."""
    first_reduce = re.search(rf"\b{_REDUCE_VERBS}\b|\bbelow\b|\bunder\b|\bless than\b", lower)
    first_increase = re.search(rf"\b{_INCREASE_VERBS}\b|\babove\b|\bgreater than\b", lower)
    if first_reduce and first_increase:
        return "reduce" if first_reduce.start() <= first_increase.start() else (
            "increase" if re.match(r"(?:increas|rais|boost|grow|expand|scal)", first_increase.group(0))
            else "improve"
        )
    if first_reduce:
        return "reduce"
    if first_increase:
        word = first_increase.group(0)
        return "improve" if word.startswith("improv") else "increase"
    return None


def extract_target(lower: str) -> Dict[str, Any]:
    """
    Distinguishes the target TYPES the spec calls out:

      "reduce CO2 by 30%"        -> 30, percent,  decrease   (relative change)
      "increase renewables 40%"  -> 40, percent,  increase
      "AQI below 40"             -> 40, absolute, below      (a LEVEL, strict)
      "AQI above 80"             -> 80, absolute, above
      "reduce CO2 to 30 Mt/year" -> 30, absolute, at_most    (a LEVEL, inclusive)
      "increase ... to 1000 MW"  -> 1000, absolute, at_least
      "reach / achieve 50%"      -> 50, absolute, reach      (resolved against the
                                    indicator's direction later)

    Returns value/unit/direction/unit_label (any may be None) — unmatched text
    is never turned into a guess.
    """
    none = {"value": None, "unit": None, "direction": None, "unit_label": None}

    def result(value, unit, direction, label=None):
        return {"value": float(value), "unit": unit, "direction": direction,
                "unit_label": _unit_label(label)}

    # 1. Relative change: "reduce ... by 30%"  /  "by at least 30 percent"
    m = re.search(
        rf"({_REDUCE_VERBS}|{_INCREASE_VERBS})\b[^.;]{{0,60}}?\bby\s+(?:at least\s+|about\s+|around\s+|nearly\s+)?{_NUM}\s*(?:%|percent\b)",
        lower,
    )
    if m:
        verb_is_reduce = re.match(_REDUCE_VERBS, m.group(1)) is not None
        return result(m.group(2), "percent", "decrease" if verb_is_reduce else "increase", "%")

    # 2. "30% reduction / decrease / increase ..."
    m = re.search(
        rf"{_NUM}\s*(?:%|percent\b)\s*(reduction|decrease|decline|cut|drop|fall|increase|rise|growth|improvement|boost)",
        lower,
    )
    if m:
        is_down = m.group(2) in ("reduction", "decrease", "decline", "cut", "drop", "fall")
        return result(m.group(1), "percent", "decrease" if is_down else "increase", "%")

    # 3. Strict level thresholds: below/under/less than  |  above/over/greater than
    m = re.search(
        rf"\b(below|under|beneath|less than|lower than|fewer than)\s+{_NUM}{_TIME_UNIT_AFTER}{_UNIT_LABEL}",
        lower,
    )
    if m:
        return result(m.group(2), "absolute", "below", m.group(3))
    m = re.search(
        rf"\b(above|over|greater than|more than|higher than|exceed\w*)\s+{_NUM}{_TIME_UNIT_AFTER}{_UNIT_LABEL}",
        lower,
    )
    if m:
        return result(m.group(2), "absolute", "above", m.group(3))

    # 4. "no more than / at most / not exceed N"  |  "at least N"
    m = re.search(
        rf"\b(no more than|at most|not (?:to )?exceed\w*|maximum of)\s+{_NUM}{_TIME_UNIT_AFTER}{_UNIT_LABEL}", lower
    )
    if m:
        return result(m.group(2), "absolute", "at_most", m.group(3))
    m = re.search(
        rf"\b(at least|no less than|minimum of)\s+{_NUM}{_TIME_UNIT_AFTER}{_UNIT_LABEL}", lower
    )
    if m:
        return result(m.group(2), "absolute", "at_least", m.group(3))

    # 5. "reduce/decrease/bring/cut ... to N"  |  "increase/raise/grow ... to N"
    m = re.search(
        rf"{_REDUCE_VERBS}\b[^.;]{{0,50}}?\bto\s+{_NUM}{_TIME_UNIT_AFTER}{_UNIT_LABEL}", lower
    ) or re.search(
        rf"\bbring\w*\b[^.;]{{0,50}}?\b(?:down\s+)?to\s+{_NUM}{_TIME_UNIT_AFTER}{_UNIT_LABEL}", lower
    )
    if m:
        return result(m.group(1), "absolute", "at_most", m.group(2))
    m = re.search(
        rf"{_INCREASE_VERBS}\b[^.;]{{0,50}}?\bto\s+{_NUM}{_TIME_UNIT_AFTER}{_UNIT_LABEL}", lower
    )
    if m:
        return result(m.group(1), "absolute", "at_least", m.group(2))

    # 6. "reach / achieve / attain / hit N(%| unit)"  (direction resolved later)
    m = re.search(
        rf"\b(?:reach\w*|achiev\w*|attain\w*|hit|get to)\s+{_NUM}{_TIME_UNIT_AFTER}{_UNIT_LABEL}", lower
    )
    if m:
        return result(m.group(1), "absolute", "reach", m.group(2))

    # 7. A bare "30%" / "30 percent" (typically a follow-up turn): a relative
    #    change; direction stays unknown until it is merged with the goal.
    m = re.search(rf"{_NUM}\s*(?:%|percent\b)", lower)
    if m:
        return result(m.group(1), "percent", None, "%")

    # A short follow-up such as "150000 tonnes/year" is an absolute final
    # value when the conversation already contains a climate goal.
    m = re.search(rf"\b{_NUM}\s*({_UNIT_LABEL})", lower)
    if m and m.group(2) and not lower[max(0, m.start() - 12):m.start()].strip().endswith("by"):
        return result(m.group(1), "absolute", "reach", m.group(2))

    return none


def extract_deadline(lower: str, today: Optional[datetime.date] = None) -> Dict[str, Any]:
    """
    Explicit years ("by 2035") and relative spans ("within 10 years", "over the
    next 15 years", "in the next 5 years", "within 24 months") resolved against
    `today`. Years that are really part of a budget/unit ("₹2050 crore") are skipped.
    """
    today = today or datetime.date.today()

    m = re.search(
        r"\b(?:within|in|over|during|for)\s+(?:the\s+)?(?:next|coming|following|upcoming|last)?\s*"
        r"(\d+(?:\.\d+)?)\s*(years?|yrs?|months?)\b",
        lower,
    )
    if m:
        amount = float(m.group(1))
        months = amount * (12 if m.group(2).startswith(("y")) else 1)
        total = today.year * 12 + (today.month - 1) + int(math.ceil(months))
        year = total // 12
        return {"year": year, "source": f"relative:{m.group(1)} {m.group(2)}"}

    years = re.findall(
        r"(?<![\d₹.])\b(20[2-9]\d)\b(?!\s*(?:cr\b|crore|lakh|lac|mw|gw|%|percent))", lower
    )
    if years:
        return {"year": int(years[-1]), "source": "explicit_year"}

    return {"year": None, "source": None}


def extract_budget_crore(lower: str) -> Optional[float]:
    """₹/Rs/INR amounts with an explicit crore/lakh unit -> crore. No unit -> not guessed."""
    patterns = [
        (rf"(?:₹|rs\.?|inr)\s*{_NUM}\s*(?:crores?|cr)\b", 1.0),
        (rf"\b{_NUM}\s*(?:crores?|cr)\b", 1.0),
        (rf"(?:₹|rs\.?|inr)\s*{_NUM}\s*(?:lakhs?|lacs?)\b", 0.01),
        (rf"\b{_NUM}\s*(?:lakhs?|lacs?)\b", 0.01),
    ]
    for pattern, factor in patterns:
        m = re.search(pattern, lower)
        if m:
            try:
                return float(m.group(1)) * factor
            except (ValueError, TypeError):
                continue
    return None


def _keyword_present(keyword: str, lower: str) -> bool:
    """Whole-word match (optional plural), so 'ev' never matches 'development'."""
    return re.search(
        rf"(?<![a-z0-9]){re.escape(keyword)}(?:s|es)?(?![a-z0-9])", lower
    ) is not None


def extract_user_facts(
    message: str,
    default_city: Optional[str] = None,
    today: Optional[datetime.date] = None,
) -> Dict[str, Any]:

    text = message.strip()
    lower = _normalise_text(text)

    # --------------------------------------------------------
    # City
    # --------------------------------------------------------

    city = None

    for alias, canonical in CITY_ALIASES.items():

        if re.search(
            rf"\b{re.escape(alias)}\b",
            lower
        ):
            city = canonical
            break

    # IMPORTANT:
    # default_city is not treated as explicit user information.
    # It is only available as application context.
    if city is None:
        city_context = default_city
    else:
        city_context = city

    # --------------------------------------------------------
    # Target (value + unit + direction), deadline, budget
    # --------------------------------------------------------

    target = extract_target(lower)
    unit_token = r"(million\s+tonnes?(?:\s*/\s*(?:year|yr))?|tonnes?(?:\s*/\s*(?:year|yr))?|gwh(?:\s*/\s*(?:year|yr))?|hectares?(?:\s*/\s*(?:year|yr))?|mt(?:\s*(?:/|per)\s*(?:year|yr|annum))?|mw|gw|kw|aqi|%)"
    baseline_match = re.search(
        rf"\bfrom\s+(?P<base>\d+(?:\.\d+)?)\s*(?P<base_unit>{unit_token})\s+to\s+(?P<target>\d+(?:\.\d+)?)\s*(?P<target_unit>{unit_token})",
        lower,
    )
    if not baseline_match:
        baseline_match = re.search(
            rf"\b(?:baseline|starting value|currently|current level)\s*(?:is|of|at|:)?\s*(?P<base>\d+(?:\.\d+)?)\s*(?P<base_unit>{unit_token})",
            lower,
        )
        if baseline_match:
            baseline_value = float(baseline_match.group("base"))
            baseline_unit_label = _unit_label(baseline_match.group("base_unit"))
        else:
            baseline_value = None
            baseline_unit_label = None
    else:
        baseline_value = float(baseline_match.group("base"))
        baseline_unit_label = _unit_label(baseline_match.group("base_unit"))
    if baseline_match and baseline_match.groupdict().get("target"):
        target = {
            "value": float(baseline_match.group("target")), "unit": "absolute",
            "direction": "at_most" if _extract_goal_action(lower) == "reduce" else "at_least",
            "unit_label": _unit_label(baseline_match.group("target_unit")),
        }
    elif baseline_match:
        target = {"value": None, "unit": None, "direction": None, "unit_label": None}
    deadline_info = extract_deadline(lower, today=today)
    budget = extract_budget_crore(lower)
    change_match = re.search(
        rf"(?:{_REDUCE_VERBS}|{_INCREASE_VERBS})\b[^.;]{{0,60}}?\bby\s+(?P<change>\d+(?:\.\d+)?)\s*(?P<change_unit>tonnes?(?:\s*/\s*(?:year|yr))?|million\s+tonnes?(?:\s*/\s*(?:year|yr))?|gwh(?:\s*/\s*(?:year|yr))?|hectares?(?:\s*/\s*(?:year|yr))?|mt(?:\s*(?:/|per)\s*(?:year|yr|annum))?)",
        lower,
    )
    desired_change_value = float(change_match.group("change")) if change_match else None
    desired_change_unit_label = _unit_label(change_match.group("change_unit")) if change_match else None

    # --------------------------------------------------------
    # Keywords
    # --------------------------------------------------------

    detected_keywords = []

    # Longest phrases first so that
    # "air pollution" is detected before "pollution".
    # Includes the new climate-domain keyword vocabulary
    # (KEYWORD_TO_DOMAIN_INDICATOR / KEYWORD_TO_NEW_INTERVENTIONS) so
    # domains the legacy KEYWORD_INTERVENTION_MAP never covered (urban
    # heat, biodiversity, disaster risk) are still detected.
    all_keyword_sources = set(KEYWORD_INTERVENTION_MAP.keys()) | set(
        KEYWORD_TO_DOMAIN_INDICATOR.keys()
    ) | set(KEYWORD_TO_NEW_INTERVENTIONS.keys())

    sorted_keywords = sorted(
        all_keyword_sources,
        key=len,
        reverse=True
    )

    for keyword in sorted_keywords:

        if _keyword_present(keyword, lower):
            detected_keywords.append(
                keyword
            )

    # Remove duplicates while preserving order.
    detected_keywords = list(
        dict.fromkeys(
            detected_keywords
        )
    )

    return {
        "city": city,
        "city_context": city_context,
        # `target` stays the bare number (legacy callers); the unit and
        # direction travel with it so they can never be confused.
        "target": target["value"],
        "target_unit": target["unit"],
        "target_direction": target["direction"],
        "target_unit_label": target["unit_label"],
        "baseline_value": baseline_value,
        "baseline_unit_label": baseline_unit_label,
        "desired_change_value": desired_change_value,
        "desired_change_unit_label": desired_change_unit_label,
        "goal_action": _extract_goal_action(lower),
        "budget": budget,
        "deadline": deadline_info["year"],
        "deadline_source": deadline_info["source"],
        "detected_keywords": detected_keywords,
    }


# ============================================================
# KEYWORD → INTERVENTION FALLBACK
# ============================================================

def derive_interventions_from_keywords(
    detected_keywords: List[str]
) -> List[str]:

    resolved = []

    for keyword in detected_keywords:

        candidates = KEYWORD_INTERVENTION_MAP.get(
            keyword,
            []
        )

        for raw_key in candidates:

            canonical = normalize_intervention_type(
                raw_key
            )

            if canonical and canonical not in resolved:

                resolved.append(
                    canonical
                )

    return resolved


# ============================================================
# LOCAL OLLAMA MODEL
# ============================================================

from app.ollama_client import OllamaError, call_ollama_json as _call_local_ollama_json

# Compatibility names for older imports. These aliases still call Ollama only.
GeminiError = OllamaError


def call_ollama_json(
    prompt: str,
    temperature: float = 0.1,
    max_output_tokens: Optional[int] = None,
    timeout: float = 120.0,
    max_attempts: Optional[int] = None,
) -> Dict[str, Any]:
    return _call_local_ollama_json(
        prompt, temperature=temperature, num_predict=max_output_tokens,
        timeout=timeout, max_attempts=max_attempts,
    )


# Backward-compatible function name. No cloud Gemini request is made.
call_gemini_json = call_ollama_json


def _ollama_enabled() -> bool:
    from app.ollama_client import ollama_base_url, ollama_model
    return bool(ollama_base_url() and ollama_model())


def _copilot_ollama_enabled() -> bool:
    """Copilot planning uses the deterministic helper by default for fast demos."""
    from app.config import settings
    return bool(settings.COPILOT_USE_OLLAMA and _ollama_enabled())


_gemini_enabled = _ollama_enabled


# ============================================================
# VALIDATE AI MODEL RESULT
# ============================================================

def _validate_model_result(
    result: Dict[str, Any],
    parsed: Dict[str, Any]
) -> Dict[str, Any]:

    intent = str(
        result.get(
            "intent",
            "ambiguous"
        )
    ).lower().strip()

    allowed_intents = {
        "casual",
        "capability_question",
        "climate_planning",
        "incomplete",
        "ambiguous",
        "invalid",
    }

    if intent not in allowed_intents:
        intent = "ambiguous"

    # --------------------------------------------------------
    # Explicitly preserve the model's null values.
    # --------------------------------------------------------

    target = result.get(
        "target"
    )

    budget = result.get(
        "budget"
    )

    deadline = result.get(
        "deadline"
    )

    # --------------------------------------------------------
    # Validate target
    # --------------------------------------------------------

    if target is not None:

        try:
            target = float(target)

            if target < 0:
                target = None

        except (
            ValueError,
            TypeError
        ):
            target = None

    # --------------------------------------------------------
    # Validate budget
    # --------------------------------------------------------

    if budget is not None:

        try:
            budget = float(budget)

            if budget < 0:
                budget = None

        except (
            ValueError,
            TypeError
        ):
            budget = None

    # --------------------------------------------------------
    # Validate deadline
    # --------------------------------------------------------

    if deadline is not None:

        try:
            deadline = int(deadline)

            if deadline < 2020 or deadline > 2100:
                deadline = None

        except (
            ValueError,
            TypeError
        ):
            deadline = None

    # --------------------------------------------------------
    # Unit / direction, and deterministic precedence.
    #
    # Numbers the user spelled out ("30%", "below 40", "₹500 crore",
    # "by 2035") were already extracted by plain code; where that
    # extraction found a value it wins over the model's, so Ollama can
    # never override a deterministic reading. Ollama only fills what the
    # regexes could not see.
    # --------------------------------------------------------

    target_unit = str(result.get("target_unit") or "").strip().lower() or None
    target_direction = str(result.get("target_direction") or "").strip().lower() or None
    target_unit_label = None

    if parsed.get("target") is not None:
        target = parsed["target"]
        target_unit = parsed.get("target_unit")
        target_direction = parsed.get("target_direction")
        target_unit_label = parsed.get("target_unit_label")
    if parsed.get("budget") is not None:
        budget = parsed["budget"]
    if parsed.get("deadline") is not None:
        deadline = parsed["deadline"]

    if target is not None and target_unit not in {"percent", "absolute"}:
        target_unit = "absolute"
    if target_unit == "percent":
        target = None
    if target is not None and target_unit == "percent" and target > 100:
        target = None
    if target is None:
        target_unit = target_direction = None

    # --------------------------------------------------------
    # City
    # --------------------------------------------------------

    city = result.get(
        "city"
    )

    if city is not None:

        city = str(
            city
        ).strip()

        if not city:
            city = None

    # --------------------------------------------------------
    # Goal
    # --------------------------------------------------------

    goal_domain = str(
        result.get(
            "goal_domain",
            ""
        )
    ).strip()

    goal_metric = str(
        result.get(
            "goal_metric",
            ""
        )
    ).strip()

    goal_direction = str(
        result.get(
            "goal_direction",
            ""
        )
    ).strip()

    # --------------------------------------------------------
    # Constraints
    # --------------------------------------------------------

    constraints = result.get(
        "constraints",
        []
    )

    if not isinstance(
        constraints,
        list
    ):
        constraints = []

    constraints = [
        str(x).strip()
        for x in constraints
        if str(x).strip()
    ]

    # --------------------------------------------------------
    # Keywords
    # --------------------------------------------------------

    detected_keywords = result.get(
        "detected_keywords",
        []
    )

    if not isinstance(
        detected_keywords,
        list
    ):
        detected_keywords = []

    detected_keywords = [
        str(x).strip().lower()
        for x in detected_keywords
        if str(x).strip()
    ]

    # Merge deterministic keywords.
    for keyword in parsed.get(
        "detected_keywords",
        []
    ):

        if keyword not in detected_keywords:

            detected_keywords.append(
                keyword
            )

    # --------------------------------------------------------
    # Unsupported requests
    # --------------------------------------------------------

    unsupported = result.get(
        "unsupported_requests",
        []
    )

    if not isinstance(
        unsupported,
        list
    ):
        unsupported = []

    unsupported = [
        str(x).strip()
        for x in unsupported
        if str(x).strip()
    ]

    # --------------------------------------------------------
    # Interventions
    # --------------------------------------------------------

    raw_interventions = result.get(
        "interventions",
        []
    )

    if not isinstance(
        raw_interventions,
        list
    ):
        raw_interventions = []

    resolved_keys = []
    priority_map = {}

    for item in raw_interventions:

        if isinstance(
            item,
            dict
        ):

            raw_type = (
                item.get("type")
                or item.get("name")
                or item.get("intervention")
            )

            priority = str(
                item.get(
                    "priority",
                    "medium"
                )
            ).lower()

        else:

            raw_type = item
            priority = "medium"

        if not raw_type:
            continue

        canonical = normalize_intervention_type(
            str(raw_type)
        )

        if not canonical:

            unsupported.append(
                str(raw_type)
            )

            continue

        if canonical not in resolved_keys:

            resolved_keys.append(
                canonical
            )

        if priority not in {
            "high",
            "medium",
            "low"
        }:

            priority = "medium"

        priority_map[canonical] = priority

    # Keep every intervention explicitly named by the user, even if Ollama
    # overlooks one of them in its structured answer.
    if intent == "climate_planning":
        for canonical in derive_interventions_from_keywords(
            parsed.get("detected_keywords", [])
        ):
            if canonical not in resolved_keys:
                resolved_keys.append(canonical)
                priority_map[canonical] = "medium"

    # --------------------------------------------------------
    # Do not generate policies for non-planning requests.
    # --------------------------------------------------------

    if intent != "climate_planning":

        resolved_keys = []
        priority_map = {}

        target = None
        target_unit = None
        target_direction = None
        budget = None
        deadline = None

    # --------------------------------------------------------
    # Build deterministic intensities.
    #
    # Ollama only selected the interventions.
    # Policy Engine calculates intensity.
    # --------------------------------------------------------

    valid_interventions = {}

    if (
        intent == "climate_planning"
        and resolved_keys
    ):

        valid_interventions = (
            allocate_intervention_intensities(
                resolved_keys,
                budget_crore=budget,
                target_pct=target if target_unit == "percent" else None,
                priorities=priority_map,
            )
        )

    # --------------------------------------------------------
    # Goal string
    # --------------------------------------------------------

    goal_parts = []

    if goal_direction:
        goal_parts.append(
            goal_direction
        )

    if goal_metric:
        goal_parts.append(
            goal_metric
        )

    if goal_domain and not goal_parts:
        goal_parts.append(
            goal_domain
        )

    goal = " ".join(
        goal_parts
    ).strip()

    # --------------------------------------------------------
    # Reply
    # --------------------------------------------------------

    reply = str(
        result.get(
            "reply",
            ""
        )
    ).strip()

    if not reply:

        if intent == "casual":

            reply = (
                "Hello! I can help you design and "
                "evaluate climate policies."
            )

        elif intent == "capability_question":

            reply = (
                "I can understand your climate-policy "
                "requirements, construct policy strategies, "
                "simulate their impacts, and compare "
                "their trade-offs."
            )

        elif intent == "climate_planning":

            reply = (
                "I understood your climate-planning "
                "requirement and mapped it to the "
                "supported policy interventions."
            )

        elif intent == "incomplete":

            reply = (
                "I need a little more information "
                "to construct the policy."
            )

        else:

            reply = (
                "I could not determine a clear "
                "climate-policy requirement."
            )

    if unsupported:

        unique_unsupported = list(
            dict.fromkeys(
                unsupported
            )
        )

        reply += (
            "\n\nUnsupported request(s): "
            + ", ".join(
                unique_unsupported
            )
        )

    deterministic_requirement = _fallback_structured_requirement(
        detected=parsed.get("detected_keywords", []),
        target=target,
        budget=budget,
        deadline=deadline,
        city=city,
        facts=parsed,
    )
    model_requested_interventions = (
        [str(x) for x in result.get("requested_interventions_v2", []) if isinstance(x, str)]
        if isinstance(result.get("requested_interventions_v2"), list)
        else []
    )
    for key in deterministic_requirement.get("requested_interventions", []):
        if key not in model_requested_interventions:
            model_requested_interventions.append(key)

    return {
        "intent": intent,

        "needs_clarification": bool(
            result.get(
                "needs_clarification",
                False
            )
        ),

        "missing_information": result.get(
            "missing_information",
            []
        ),

        "correction": str(
            result.get(
                "correction",
                ""
            )
        ),

        "city": city,

        "goal": goal,

        "target": target,
        "budget": budget,
        "deadline": deadline,

        "constraints": constraints,

        "detected_keywords":
            detected_keywords,

        "suggested_interventions":
            valid_interventions,

        "reply": reply,

        "ai_used": True,

        "requirement": {

            "city": city,

            "goal": {
                "domain": goal_domain,
                "metric": goal_metric,
                "direction": goal_direction,
                "target": target,
            },

            "constraints": {
                "budget_crore": budget,
                "deadline": deadline,
                "other": constraints,
            },

            "interventions": [
                {
                    "type": key,
                    "priority": priority_map.get(
                        key,
                        "medium"
                    ),
                }
                for key in resolved_keys
            ],
        },

        "unsupported_interventions":
            list(dict.fromkeys(unsupported)),

        "structured_requirement": build_structured_requirement(
            intent=intent,
            domain=("renewable_energy" if (target_unit_label or parsed.get("baseline_unit_label") or "").lower().startswith("gwh") else str(result.get("domain") or "").strip() or None),
            indicator=("renewable_generation_gwh" if (target_unit_label or parsed.get("baseline_unit_label") or "").lower().startswith("gwh") else str(result.get("indicator") or "").strip() or None),
            goal_action=(
                str(result.get("goal_action") or "").strip() or parsed.get("goal_action")
            ),
            target_value=target,
            target_unit=target_unit,
            target_direction=target_direction,
            target_unit_label=target_unit_label,
            baseline_value=parsed.get("baseline_value"),
            baseline_unit_label=parsed.get("baseline_unit_label"),
            budget_value=budget,
            budget_currency=str(result.get("budget_currency") or "").strip() or None,
            budget_unit=str(result.get("budget_unit") or "").strip() or None,
            deadline=deadline,
            requested_interventions=model_requested_interventions,
            constraints=constraints,
            location=(
                str(result.get("location")).strip()
                if result.get("location")
                else city
            ),
            missing_information=result.get("missing_information", []) or [],
            unsupported_requests=unsupported,
        ),
    }


# Backward-compatible test/import alias; validation is provider independent.
_validate_gemini_result = _validate_model_result


# ============================================================
# MAIN COPILOT FUNCTION
# ============================================================

FALLBACK_MESSAGE = "The AI service is unavailable. The built-in climate parser was used."


def answer_general_question(message: str) -> str:
    """Answer ordinary chat without asking the policy extractor to create a plan."""
    if not _copilot_ollama_enabled():
        return "I can answer general climate questions. Tell me what you would like to know."
    prompt = f"""You are the ClimateVerse general chat assistant.
Answer the user's question in clear, everyday language in 1 to 4 short sentences.
For greetings, greet them naturally. Do not create a climate policy, target,
budget, deadline, intervention list, or simulated result. If you do not know an
answer, say so plainly. Return JSON with one field: reply.

USER MESSAGE:
{message}
"""
    try:
        reply = call_ollama_json(prompt).get("reply")
        if isinstance(reply, str) and reply.strip():
            return reply.strip()
    except Exception as exc:
        logger.warning(
            "Ollama general-chat call failed [category=%s]",
            getattr(exc, "category", "ollama_error"),
        )
    return (
        "I can help with general climate questions, but the AI service is unavailable right now."
    )


def _gemini_enabled() -> bool:
    """Compatibility check; all model-backed features use local Ollama."""
    return _ollama_enabled()


def analyze_message(
    message: str,
    city: Optional[str] = None,
    today: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """
    Ollama first (validated structured output); the deterministic parser
    is used if Ollama cannot provide a usable response. Failures
    are logged without exposing internal request data, and the response carries a safe,
    classified summary (`ai_error`) — never the key or a stack trace.
    """

    parsed = extract_user_facts(
        message,
        default_city=city,
        today=today,
    )

    # Do not ask a generative model to guess a climate goal from a vague
    # phrase such as "Climate Planning". Without an explicit climate topic,
    # use deterministic extraction so an unrelated message cannot turn into
    # invented interventions or targets.
    if not parsed.get("detected_keywords"):
        result = _deterministic_analysis(parsed)
        result["ai_used"] = False
        result["fallback_used"] = False
        result["ai_error"] = None
        result["message"] = None
        return result

    # Absolute change amounts need arithmetic against a known baseline. Keep
    # this path deterministic so the model cannot reinterpret the change as
    # the final target value.
    if parsed.get("desired_change_value") is not None:
        result = _deterministic_analysis(parsed)
        result["ai_used"] = False
        result["fallback_used"] = False
        result["ai_error"] = None
        result["message"] = None
        return result

    if not _copilot_ollama_enabled():
        result = _deterministic_analysis(parsed)
        result["ai_used"] = False
        result["fallback_used"] = False
        result["ai_error"] = None
        result["message"] = None
        return result

    ai_error: Optional[Dict[str, str]] = None
    try:
        local_result = analyze_with_ollama(message, parsed)
        result = _validate_model_result(local_result, parsed)
        result["ai_used"] = True
        result["fallback_used"] = False
        result["ai_error"] = None
        result["message"] = None
        return result
    except Exception as exc:
        category = getattr(exc, "category", "ollama_error")
        error_text = str(exc)[:200]
        logger.warning("Ollama Copilot call failed [category=%s]: %s", category, error_text)
        ai_error = {"category": category, "message": error_text}

    result = _deterministic_analysis(parsed)
    result["ai_used"] = False
    result["fallback_used"] = True
    result["ai_error"] = ai_error
    result["message"] = FALLBACK_MESSAGE
    return result


def _deterministic_analysis(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic (no-AI) analysis — uses only explicitly detected information."""

    detected = parsed.get(
        "detected_keywords",
        []
    )

    resolved = (
        derive_interventions_from_keywords(
            detected
        )
    )

    priorities = {
        key: "medium"
        for key in resolved
    }

    interventions = {}

    if resolved:

        interventions = (
            allocate_intervention_intensities(
                resolved,
                budget_crore=parsed.get(
                    "budget"
                ),
                target_pct=(
                    parsed.get("target")
                    if parsed.get("target_unit") == "percent"
                    else None
                ),
                priorities=priorities,
            )
        )

    structured = _fallback_structured_requirement(
        detected=detected,
        target=parsed.get("target"),
        budget=parsed.get("budget"),
        deadline=parsed.get("deadline"),
        city=parsed.get("city"),
        facts=parsed,
    )

    # A request is genuinely ambiguous only if BOTH the legacy
    # (old-registry) resolver and the new domain/indicator/
    # intervention resolver found nothing. If the new registry
    # recognized a domain the legacy simulation engine doesn't
    # cover yet (e.g. urban_heat), this is still a real,
    # understood climate-planning request — just one the numeric
    # engine can't simulate until that domain's module ships.
    recognized_by_new_registry = bool(
        structured["domain"]
        or structured["requested_interventions"]
    )

    if not resolved and not recognized_by_new_registry:

        return {
            "intent": "ambiguous",
            "needs_clarification": True,
            "missing_information": [],
            "correction": "",

            "city": parsed.get(
                "city"
            ),

            "goal": "",

            "target": None,
            "budget": None,
            "deadline": None,

            "constraints": [],

            "detected_keywords":
                detected,

            "suggested_interventions":
                {},

            "reply": (
                "I could not map your request to "
                "a supported ClimateVerse intervention."
            ),

            "ai_used": False,

            "requirement": None,

            "unsupported_interventions": [],

            # Keep any facts the user DID state ("30% with 500 crore by
            # 2035", "AQI below 40") so a follow-up message can be merged
            # into the conversation's requirement; nothing is invented, so
            # "Namaste" still yields all-null.
            "structured_requirement": dict(structured, intent_type="ambiguous"),

        }

    goal = describe_goal(structured) or (
        "Climate planning: " + ", ".join(detected[:3]) if detected else ""
    )

    reply = (
        "I mapped your request to the "
        "supported ClimateVerse interventions."
    )

    if not resolved and recognized_by_new_registry:
        # Understood the domain/intervention, but the legacy
        # 0-100-intensity simulation engine doesn't model this
        # domain yet (see Phase 7: modular simulation engine).
        reply = (
            "I understood this as a "
            f"{structured['domain']} request, but numeric "
            "simulation for this domain isn't available yet in "
            "this build — only the interventions/impacts listed "
            "in the structured requirement are known so far."
        )

    return {
        "intent": "climate_planning",

        "needs_clarification": False,

        "missing_information": [],

        "correction": "",

        "city": parsed.get(
            "city"
        ),

        "goal": goal,

        "target": (structured.get("goal") or {}).get("target_value"),

        "budget": parsed.get(
            "budget"
        ),

        "deadline": parsed.get(
            "deadline"
        ),

        "constraints": [],

        "detected_keywords":
            detected,

        "suggested_interventions":
            interventions,

        "reply": reply,

        "ai_used": False,

        "requirement": {
            "city": parsed.get(
                "city"
            ),

            "goal": {
                "domain": "climate",
                "metric": "",
                "direction": "",
                "target": parsed.get(
                    "target"
                ),
            },

            "constraints": {
                "budget_crore":
                    parsed.get(
                        "budget"
                    ),
                "deadline":
                    parsed.get(
                        "deadline"
                    ),
            },

            "interventions": [
                {
                    "type": key,
                    "priority": "medium",
                }
                for key in resolved
            ],
        },

        "unsupported_interventions": [],

        "structured_requirement": structured,
    }


def describe_goal(structured: Dict[str, Any]) -> str:
    """Short legacy goal label, e.g. 'Reduce CO2 emissions' (user's own verb is kept)."""
    goal = structured.get("goal") or {}
    indicator = INDICATOR_REGISTRY.get(goal.get("indicator") or "")
    if not indicator or not goal.get("action"):
        return ""
    words = [
        w if (any(c.isdigit() for c in w) or (w.isupper() and len(w) <= 4)) else w.lower()
        for w in indicator["name"].split()
    ]
    return f"{goal['action'].capitalize()} {' '.join(words)}"


def _fallback_structured_requirement(
    detected: List[str],
    target: Optional[float],
    budget: Optional[float],
    deadline: Optional[int],
    city: Optional[str],
    facts: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Deterministic (no-AI) best-effort extraction. Domain/indicator
    come from goal keywords; `requested_interventions` come ONLY from
    keywords that actually name an intervention (never from goal words
    like "CO2" or "heat"). If the user named an intervention but no
    goal, the domain/indicator are inferred from that intervention's
    registry entry. Falls back to null rather than defaulting to CO2.

    The target keeps its TYPE: percent change vs absolute level, with
    direction and unit label; a target whose unit cannot be measured by
    the resolved indicator is moved to `constraints` rather than compared.
    """
    facts = facts or {}

    domain: Optional[str] = None
    indicator: Optional[str] = None

    detected_set = set(detected)
    for keyword, match in KEYWORD_TO_DOMAIN_INDICATOR.items():
        if keyword in detected_set:
            domain, indicator = match
            break

    measurement_unit = facts.get("target_unit_label") or facts.get("baseline_unit_label") or facts.get("desired_change_unit_label")
    if measurement_unit and str(measurement_unit).lower().startswith("gwh") and domain == "renewable_energy":
        indicator = "renewable_generation_gwh"
    if domain == "waste_management":
        if "recycling" in detected_set or "recycle" in detected_set:
            indicator = "recycled_tonnes"
        elif "segregation" in detected_set or "segregate" in detected_set:
            indicator = "segregated_households"

    desired_change = facts.get("desired_change_value")
    desired_unit = facts.get("desired_change_unit_label")
    if target is None and desired_change is not None and indicator:
        base_value = facts.get("baseline_value")
        if base_value is None:
            base_value = BASELINE.get(indicator, {}).get("value")
        if base_value is not None and target_unit_compatible(indicator, desired_unit):
            change_action = facts.get("goal_action") or (
                "reduce" if INDICATOR_REGISTRY[indicator]["direction"] == "lower_is_better" else "increase"
            )
            target = base_value - desired_change if change_action == "reduce" else base_value + desired_change
            facts["target"] = target
            facts["target_unit"] = "absolute"
            facts["target_direction"] = "at_most" if change_action == "reduce" else "at_least"
            facts["target_unit_label"] = desired_unit

    requested: List[str] = []
    for keyword in detected:
        if keyword in GOAL_ONLY_KEYWORDS:
            continue
        for old_key in KEYWORD_INTERVENTION_MAP.get(keyword, []):
            new_key = OLD_TO_NEW_INTERVENTION.get(old_key)
            if new_key and new_key not in requested:
                requested.append(new_key)
        for new_key in KEYWORD_TO_NEW_INTERVENTIONS.get(keyword, []):
            if new_key not in requested:
                requested.append(new_key)

    if not domain and requested:
        first = INTERVENTION_REGISTRY[requested[0]]
        domain = first["domain"]
        primary = next((i for i in first["impacts"] if i["is_primary"]), None)
        indicator = primary["indicator"] if primary else None

    # The verb the user actually used wins; otherwise the indicator's own direction.
    goal_action = facts.get("goal_action")
    if indicator and goal_action is None:
        direction = INDICATOR_REGISTRY[indicator]["direction"]
        goal_action = "reduce" if direction == "lower_is_better" else "increase"

    constraints: List[str] = []
    target_unit = facts.get("target_unit") if target is not None else None
    target_direction = facts.get("target_direction") if target is not None else None
    unit_label = facts.get("target_unit_label") if target is not None else None

    if target is not None:
        if (
            target_unit == "absolute"
            and unit_label == "%"
            and target_direction == "reach"
            and indicator
            and indicator_unit_family(indicator) != "percent"
        ):
            # e.g. "reach 80% EV adoption": a level of something the registry
            # does not track as an indicator.
            constraints.append(f"Unmodelled target: {target:g}% (not a tracked indicator for {indicator})")
            target = target_unit = target_direction = unit_label = None
        elif indicator and target_unit == "absolute" and not target_unit_compatible(indicator, unit_label):
            constraints.append(
                f"Unmodelled target: {target:g} {unit_label} cannot be measured by "
                f"{INDICATOR_REGISTRY[indicator]['name'] if indicator else 'the identified indicator'}"
            )
            target = target_unit = target_direction = unit_label = None

    return build_structured_requirement(
        intent="climate_planning",
        domain=domain,
        indicator=indicator,
        goal_action=goal_action,
        target_value=target,
        target_unit=target_unit,
        target_direction=target_direction,
        target_unit_label=unit_label,
        baseline_value=facts.get("baseline_value"),
        baseline_unit_label=facts.get("baseline_unit_label"),
        desired_change_value=facts.get("desired_change_value"),
        desired_change_unit_label=facts.get("desired_change_unit_label"),
        budget_value=budget,
        budget_currency="INR" if budget is not None else None,
        budget_unit="crore" if budget is not None else None,
        deadline=deadline,
        requested_interventions=requested,
        constraints=constraints,
        location=city,
        missing_information=[],
    )


# ============================================================
# CONVERSATION CONTEXT + READINESS
# ============================================================

def merge_requirements(
    previous: Optional[Dict[str, Any]],
    current: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Fold this message's structured_requirement into the one accumulated
    earlier in the conversation. A value stated now wins; anything not
    restated is kept from before; named interventions accumulate.
    Nothing is ever invented — a field stays null until the user says it.
    """
    if not previous:
        return current
    previous_has_content = bool(previous.get("domain")) or any(
        [
            (previous.get("goal") or {}).get("target_value") is not None,
            (previous.get("goal") or {}).get("desired_change_value") is not None,
            previous.get("budget"),
            previous.get("deadline"),
        ]
    )
    if not previous_has_content:
        return current

    prev_goal = previous.get("goal") or {}
    cur_goal = current.get("goal") or {}

    # The topic changes only if the new message names a new domain.
    topic = cur_goal if current.get("domain") else prev_goal
    domain = current.get("domain") or previous.get("domain")

    domain_changed = bool(
        current.get("domain") and current.get("domain") != previous.get("domain")
    )

    # A target is taken as one unit: value + unit + direction + label
    # always come from the same turn, so "30%" can never inherit "below"
    # from an earlier "AQI below 40". Targets also describe a particular
    # topic, so a new climate goal starts without the previous topic's target.
    target_source = (
        cur_goal
        if domain_changed or cur_goal.get("target_value") is not None
        else prev_goal
    )
    target_value = target_source.get("target_value")
    target_unit = target_source.get("target_unit")
    target_direction = target_source.get("target_direction")
    target_unit_label = target_source.get("target_unit_label")

    def union(key: str) -> List[str]:
        return list(dict.fromkeys(
            list(previous.get(key) or []) + list(current.get(key) or [])
        ))

    # A domain switch starts a fresh set of requested interventions.
    if domain_changed:
        requested = list(current.get("requested_interventions") or [])
    else:
        requested = union("requested_interventions")

    merged = dict(current)
    merged.update({
        "domain": domain,
        "goal": {
            "action": topic.get("action"),
            "indicator": topic.get("indicator"),
            "target_value": target_value,
            "target_unit": target_unit if target_value is not None else None,
            "target_direction": target_direction if target_value is not None else None,
            "target_unit_label": target_unit_label if target_value is not None else None,
            "baseline_value": (
                cur_goal.get("baseline_value")
                if cur_goal.get("baseline_source") == "user_provided"
                else topic.get("baseline_value")
                if topic.get("baseline_value") is not None
                else BASELINE.get(topic.get("indicator") or "", {}).get("value")
            ),
            "baseline_source": (
                "user_provided" if cur_goal.get("baseline_source") == "user_provided"
                else topic.get("baseline_source") or ("model_assumption" if BASELINE.get(topic.get("indicator") or "") else None)
            ),
            "desired_change_value": (
                cur_goal.get("desired_change_value")
                if cur_goal.get("desired_change_value") is not None
                else topic.get("desired_change_value")
            ),
            "desired_change_unit_label": cur_goal.get("desired_change_unit_label") or topic.get("desired_change_unit_label"),
        },
        "budget": current.get("budget") or previous.get("budget"),
        "deadline": current.get("deadline") or previous.get("deadline"),
        "location": current.get("location") or previous.get("location"),
        "requested_interventions": requested,
        "unsupported_requests": union("unsupported_requests"),
        "constraints": union("constraints"),
    })
    merged_goal = merged["goal"]
    if merged_goal.get("target_value") is None and merged_goal.get("desired_change_value") is not None and merged_goal.get("baseline_value") is not None:
        action = merged_goal.get("action") or "improve"
        lower_is_better = INDICATOR_REGISTRY.get(merged_goal.get("indicator") or "", {}).get("direction") == "lower_is_better"
        reduce = action == "reduce" or (action == "improve" and lower_is_better)
        amount = merged_goal["desired_change_value"]
        merged_goal["target_value"] = max(0.0, merged_goal["baseline_value"] - amount if reduce else merged_goal["baseline_value"] + amount)
        merged_goal["target_unit"] = "absolute"
        merged_goal["target_direction"] = "at_most" if reduce else "at_least"
        merged_goal["target_unit_label"] = merged_goal.get("desired_change_unit_label")
    if merged_goal["target_value"] is not None:
        merged_goal["target_direction"] = normalize_target_direction(
            merged_goal.get("target_direction"),
            merged_goal.get("target_unit"),
            merged_goal.get("indicator"),
            merged_goal.get("action"),
        )
    return merged


_DIRECTION_WORDS = {
    "below": "below", "above": "above", "at_most": "to", "at_least": "to",
}


def _describe_target(goal: Dict[str, Any]) -> str:
    value = goal["target_value"]
    if goal.get("target_unit") == "percent":
        return f" by {value:g}%"
    label = goal.get("target_unit_label")
    indicator = INDICATOR_REGISTRY.get(goal.get("indicator") or "")
    unit = (label if label and label != "%" else (indicator["unit"] if indicator else "")).strip()
    if label == "%" or (indicator and indicator["unit"] == "%"):
        unit = "%"
    word = _DIRECTION_WORDS.get(goal.get("target_direction") or "", "to")
    return f" {word} {value:g}{unit if unit == '%' else (' ' + unit if unit else '')}"


def describe_requirement(requirement: Dict[str, Any]) -> str:
    """One readable sentence summarizing what has been understood so far."""
    goal = requirement.get("goal") or {}
    indicator = INDICATOR_REGISTRY.get(goal.get("indicator") or "")
    subject = indicator["name"] if indicator else (requirement.get("domain") or "").replace("_", " ")
    action = goal.get("action") or "improve"

    text = f"{action} {subject}"
    if goal.get("target_value") is not None:
        text = f"{action} {subject}{_describe_target(goal)}"
    if requirement.get("location"):
        text += f" in {requirement['location']}"
    extras = []
    budget = requirement.get("budget")
    if budget:
        extras.append(f"a budget of ₹{budget['value']:g} {budget.get('unit', 'crore')}")
    if requirement.get("deadline"):
        extras.append(f"by {requirement['deadline']}")
    if extras:
        text += ", with " + " ".join(extras) if budget else ", " + " ".join(extras)
    named = requirement.get("requested_interventions") or []
    if named:
        text += " (using " + ", ".join(n.replace("_", " ") for n in named) + ")"
    return text


REQUIREMENT_PROMPTS = {
    "budget": "a maximum budget (e.g. \"₹500 crore\")",
    "deadline": "a deadline year (e.g. \"by 2035\")",
    "target": "a desired final value and unit (for example 150,000 tonnes/year); if you cannot provide one, share a budget to compare affordable options",
    "baseline": "the current starting value and unit; a model baseline is used only where one is available",
}


def assess_requirement(requirement: Dict[str, Any]) -> Dict[str, Any]:
    """
    A climate goal is enough to build a policy. Targets, budgets, and
    deadlines remain optional inputs that can tailor evaluation and
    implementation estimates.
    """
    goal = requirement.get("goal") or {}
    if not requirement.get("domain"):
        return {
            "ready_to_build": False,
            "needs_clarification": True,
            "missing": [
                "the climate goal — for example reduce CO2 emissions, "
                "reduce deforestation, reduce urban heat or improve water availability"
            ],
        }

    missing_keys = []
    if goal.get("target_value") is not None and goal.get("baseline_value") is None:
        missing_keys.append("baseline")
    if goal.get("desired_change_value") is not None and goal.get("baseline_value") is None:
        missing_keys.append("baseline")
    if goal.get("target_value") is None and goal.get("desired_change_value") is None and not requirement.get("budget"):
        missing_keys.append("target")
    if not requirement.get("budget"):
        missing_keys.append("budget")
    if not requirement.get("deadline"):
        missing_keys.append("deadline")

    return {
        "ready_to_build": (goal.get("target_value") is not None and goal.get("baseline_value") is not None) or (goal.get("target_value") is None and requirement.get("budget") is not None),
        "needs_clarification": not ((goal.get("target_value") is not None and goal.get("baseline_value") is not None) or (goal.get("target_value") is None and requirement.get("budget") is not None)),
        "missing": [REQUIREMENT_PROMPTS[k] for k in missing_keys],
        "missing_keys": missing_keys,
    }


# ============================================================
# BACKWARD COMPATIBILITY
# ============================================================

def parse_message(
    message: str
) -> Dict[str, Any]:
    """
    Compatibility wrapper used by older routes.

    New code should use analyze_message().
    """

    return analyze_message(
        message
    )
