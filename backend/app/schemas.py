from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


# ============================================================
# AUTHENTICATION
# ============================================================

class RegisterRequest(BaseModel):
    email: str
    password: str
    full_name: str = ""
    role: str = "User"


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: Dict[str, Any]


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str

    class Config:
        from_attributes = True


# ============================================================
# COPILOT
# ============================================================

class CopilotRequest(BaseModel):
    message: str

    # None means the user did not explicitly provide a city.
    city: Optional[str] = None

    # The structured_requirement accumulated so far in this conversation
    # (the previous reply's `structured_requirement`). Lets a follow-up like
    # "30% with 500 crore by 2035" complete an earlier "reduce CO2" request
    # instead of being parsed in isolation.
    context: Optional[Dict[str, Any]] = None


class CopilotResponse(BaseModel):
    city: Optional[str] = None

    goal: str = ""

    # None means the user did not provide these values.
    target: Optional[float] = None
    budget: Optional[float] = None
    deadline: Optional[int] = None

    constraints: List[str] = Field(
        default_factory=list
    )

    detected_keywords: List[str] = Field(
        default_factory=list
    )

    # Backward-compatible field.
    #
    # IMPORTANT:
    # Ollama does NOT generate these numeric intensities.
    # They are calculated by the deterministic Policy Engine.
    suggested_interventions: Dict[str, float] = Field(
        default_factory=dict
    )

    reply: str = ""

    ai_used: bool = False

    # Main structured requirement consumed by the
    # Policy Engine / Scenario system.
    requirement: Optional[Dict[str, Any]] = None

    unsupported_interventions: List[str] = Field(
        default_factory=list
    )

    # New (Phase 3) generalized climate requirement — domain +
    # indicator validated against the climate-knowledge registry
    # rather than free text. See app/copilot.py:build_structured_requirement.
    # Shape: {intent_type, domain, goal:{action,indicator,target_value,
    # target_unit}, budget:{value,currency,unit}|null, deadline,
    # requested_interventions, constraints, location, missing_information}
    structured_requirement: Optional[Dict[str, Any]] = None

    # Conversation state. These were produced by the Copilot all along but
    # were silently dropped by this response model, so the UI could never
    # see them.
    intent: str = ""
    needs_clarification: bool = False
    missing_information: List[str] = Field(default_factory=list)
    correction: str = ""

    # True once a goal plus a target (or named interventions) are known —
    # the point at which "Build Policy" is offered. A missing budget never
    # blocks; costs are then shown as estimates.
    ready_to_build: bool = False

    # Target TYPE: "percent" (relative change) | "absolute" (a level), and
    # its direction (decrease|increase|below|above|at_most|at_least).
    target_unit: Optional[str] = None
    target_direction: Optional[str] = None

    # AI transparency. `ai_error` is a SAFE summary ({category, message});
    # the real exception is only ever written to the server log.
    fallback_used: bool = False
    ai_error: Optional[Dict[str, str]] = None
    message: Optional[str] = None


# ============================================================
# SCENARIO
# ============================================================

class ScenarioCreate(BaseModel):
    city_id: str
    name: str

    goal: str = "Reduce carbon emissions"

    # Do not use fake values such as 40% or ₹1000 crore.
    target_pct: Optional[float] = None
    budget_crore: Optional[float] = None

    start_year: int = 2025
    end_year: int = 2050

    # This can contain either:
    #
    # {
    #     "solar_expansion": 50,
    #     "ev_adoption": 30
    # }
    #
    # or structured intervention objects, depending on
    # the scenario creation route.
    interventions: Dict[str, Any] = Field(
        default_factory=dict
    )

    constraints: List[Any] = Field(
        default_factory=list
    )


class ScenarioOut(BaseModel):
    id: str
    city_id: str
    name: str

    goal: str

    target_pct: Optional[float] = None
    budget_crore: Optional[float] = None

    start_year: int
    end_year: int

    interventions: Dict[str, Any]
    constraints: List[Any]

    class Config:
        from_attributes = True


# ============================================================
# POLICY
# ============================================================

class PolicyGenerateRequest(BaseModel):
    scenario_id: str

    count: int = 5

    # Optional direct prompt for backward compatibility.
    prompt: Optional[str] = None


class PolicyOptimizeRequest(BaseModel):
    scenario_id: str

    # balanced, cost, co2, jobs
    priority: str = "balanced"


# ============================================================
# SIMULATION
# ============================================================

class SimulationRunRequest(BaseModel):
    scenario_id: str
    policy_id: Optional[str] = None


# ============================================================
# AGENTS
# ============================================================

class AgentRunRequest(BaseModel):
    policy_id: str


class DebateRunRequest(BaseModel):
    policy_id: str
    topic: Optional[str] = None


# ============================================================
# DISASTER
# ============================================================

class DisasterSimulateRequest(BaseModel):
    city_id: str
    disaster_type: str
    year: int = 2030
    severity: float = 0.5


class DisasterPredictRequest(BaseModel):
    scenario_id: str
    policy_id: Optional[str] = None


# ============================================================
# EMPLOYMENT
# ============================================================

class EmploymentAnalyzeRequest(BaseModel):
    scenario_id: Optional[str] = None
    policy_id: Optional[str] = None

    closures: List[Dict[str, Any]] = Field(
        default_factory=list
    )

    expansions: List[Dict[str, Any]] = Field(
        default_factory=list
    )


# ============================================================
# ECONOMY
# ============================================================

class EconomyAnalyzeRequest(BaseModel):
    scenario_id: str
    policy_id: Optional[str] = None


# ============================================================
# CITIZEN
# ============================================================

class CitizenAnalyzeRequest(BaseModel):
    scenario_id: str
    policy_id: Optional[str] = None


# ============================================================
# REPORT
# ============================================================

class ReportGenerateRequest(BaseModel):
    scenario_id: str
    policy_id: Optional[str] = None

    report_type: str = "Executive Summary"

    format: str = "markdown"