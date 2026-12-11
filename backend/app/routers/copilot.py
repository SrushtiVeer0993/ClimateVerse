from fastapi import APIRouter
import re

from app.schemas import CopilotRequest, CopilotResponse
from app.copilot import (
    REQUIREMENT_PROMPTS,
    parse_message,
    answer_general_question,
    merge_requirements,
    assess_requirement,
    describe_requirement,
)


router = APIRouter(
    prefix="/api/copilot",
    tags=["copilot"],
)


@router.post(
    "/analyze",
    response_model=CopilotResponse,
)
def analyze(req: CopilotRequest):
    message = req.message.strip()
    lower = message.lower()
    greeting = bool(re.match(
        r"^(?:hi|hello|hey|namaste|good morning|good afternoon|good evening)\b",
        lower,
    ))
    question_only = bool(re.match(r"^(what|why|how|when|where|who|which|is|are|can you explain)\b", lower))
    policy_cue = bool(re.search(
        r"\b(i want|my goal|create a policy|build a policy|plan to|help me plan|design a policy|policy for)\b",
        lower,
    ))
    budget_only_opt_out = bool(re.search(
        r"\b(?:budget\s+only|use\s+(?:the\s+)?budget|no\s+target|skip\s+(?:the\s+)?target|"
        r"(?:don['’]?t|cannot|can['’]?t)\s+(?:provide|give|specify|set)\s+(?:a\s+)?(?:target|baseline)|"
        r"(?:don['’]?t|cannot|can['’]?t)\s+(?:provide|give|specify)\s+(?:one|it))\b",
        lower,
    ))
    if greeting and not re.search(
        r"\b(want|policy|policies|plan|reduce|improve|increase|cut|make|build|create|target|design|achieve)\b",
        lower,
    ):
        return {
            "intent": "casual",
            "needs_clarification": False,
            "ready_to_build": False,
            "reply": "Hi! Tell me your climate goal, and I’ll help you plan it.",
            "structured_requirement": {"intent_type": "casual", "domain": None},
        }

    if question_only and not policy_cue:
        return {
            "intent": "general_question",
            "needs_clarification": False,
            "ready_to_build": False,
            "reply": answer_general_question(message),
            "structured_requirement": None,
        }

    result = parse_message(message)
    parsed_req = result.get("structured_requirement") or {}
    has_new_details = bool(
        (parsed_req.get("goal") or {}).get("target_value") is not None
        or parsed_req.get("budget")
        or parsed_req.get("deadline")
        or parsed_req.get("requested_interventions")
    )
    # A numeric answer or correction can be a valid follow-up even without
    # repeating the climate goal. Unrelated chat must never inherit context.
    continue_request = (
        bool(parsed_req.get("domain")) or has_new_details or budget_only_opt_out
    )

    # The application currently uses Pune as the fixed city.
    # If the parser did not return a city, set Pune here.
    if not result.get("city"):
        result["city"] = "Pune"

    structured = result.get("structured_requirement") or {}

    # ------------------------------------------------------------
    # Conversation context: fold this message into the requirement
    # built up over earlier turns, so "Reduce CO2." followed by
    # "30% with 500 crore by 2035" becomes one complete requirement
    # instead of two unrelated parses.
    # ------------------------------------------------------------
    if req.context and continue_request:
        structured = merge_requirements(req.context, structured)

    if budget_only_opt_out and structured.get("budget"):
        goal = structured.setdefault("goal", {})
        goal.update({
            "target_value": None,
            "target_unit": None,
            "target_direction": None,
            "target_unit_label": None,
            "desired_change_value": None,
            "desired_change_unit_label": None,
        })
        structured["policy_mode"] = "budget_only"

    if not structured.get("location"):
        structured["location"] = result["city"]

    # ------------------------------------------------------------
    # What does the Policy Engine still need from the user?
    # ------------------------------------------------------------
    assessment = assess_requirement(structured)
    structured["missing_information"] = assessment["missing"]
    result["structured_requirement"] = structured

    # Target type travels with the requirement (percent change vs absolute level).
    goal = structured.get("goal") or {}
    result["target_unit"] = goal.get("target_unit")
    result["target_direction"] = goal.get("target_direction")
    if goal.get("target_value") is not None:
        result["target"] = goal.get("target_value")
    else:
        result["target"] = None
    result["target_unit_label"] = goal.get("target_unit_label")
    structured["policy_mode"] = "target" if goal.get("target_value") is not None else "budget_only" if structured.get("budget") else None
    if (structured.get("budget") or {}).get("value") is not None:
        result["budget"] = structured["budget"]["value"]
    if structured.get("deadline"):
        result["deadline"] = structured["deadline"]

    result["ready_to_build"] = assessment["ready_to_build"]
    result["needs_clarification"] = assessment["needs_clarification"]
    result["missing_information"] = assessment["missing"]

    # The goal is now known (possibly via context) — this is a climate
    # planning request, not the "ambiguous" a lone follow-up parses as.
    if structured.get("domain"):
        result["intent"] = "climate_planning"

    if assessment["needs_clarification"]:
        # No climate goal yet (a greeting, or something off-topic). A real
        # LLM reply is kept; otherwise guide the user rather than emit the
        # parser's internal "could not map" sentence.
        if structured.get("domain"):
            requested_info = "; ".join(assessment["missing"])
            result["reply"] = (
                f"To compare your climate plan, please provide {requested_info}. "
                "If you cannot provide a target or starting value, say ‘use budget only’ and I’ll compare affordable options."
            )
        elif not (result.get("ai_used") and result.get("reply")):
            result["reply"] = (
                "Tell me the climate goal you'd like to work on — for example "
                "reduce CO2 emissions, reduce deforestation, reduce urban heat "
                "or improve water availability. You can include a target, "
                "budget or deadline if helpful."
            )
    else:
        understood = f"Understood: {describe_requirement(structured)}."
        keys = assessment.get("missing_keys", [])
        asks = [REQUIREMENT_PROMPTS[k] for k in keys]

        def _join(items):
            return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]

        if not asks:
            follow_up = "Click Build Policy to generate policy options."
        elif assessment["ready_to_build"]:
            follow_up = (
                f"You can also give me {_join(asks)} for a more tailored result — "
                "or click Build Policy now. Costs and outcomes are estimates."
            )
        else:
            follow_up = (
                "Click Build Policy to generate policy options."
            )

        # Keep a real LLM reply's conversational understanding.
        lead = result["reply"] if result.get("ai_used") and result.get("reply") else understood
        result["reply"] = f"{lead} {follow_up}"

    return result
