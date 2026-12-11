from typing import Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas

from app.policy_engine import (
    generate_policies,
    score_policy,
    describe_custom_policy,
    normalize_intervention_type,
    allocate_intervention_intensities,
)

from app.copilot import parse_message


router = APIRouter(
    prefix="/api/policies",
    tags=["policies"]
)


# ============================================================
# POLICY SERIALIZATION
# ============================================================

def _policy_out(
    p: models.Policy
) -> Dict[str, Any]:
    snapshot = p.candidate_snapshot or {}
    intervention_ids = snapshot.get("interventions") or []
    intervention_details = []
    if p.source == "v2" and intervention_ids:
        from app.implementation_planner import INTERVENTION_REGISTRY, PLAYBOOKS

        intervention_details = [
            {
                "name": INTERVENTION_REGISTRY[intervention_id]["name"],
                "explanation": PLAYBOOKS[intervention_id]["mechanism"],
            }
            for intervention_id in intervention_ids
            if intervention_id in PLAYBOOKS and intervention_id in INTERVENTION_REGISTRY
        ]

    return {
        "id": p.id,
        "scenario_id": p.scenario_id,

        "name": p.name,
        "description": p.description,

        "interventions": p.interventions,

        "cost_crore": p.cost_crore,

        "co2_reduction_pct":
            p.co2_reduction_pct,

        "aqi_impact":
            p.aqi_impact,

        "water_impact_pct":
            p.water_impact_pct,

        "jobs_created":
            p.jobs_created,

        "gdp_impact_pct":
            p.gdp_impact_pct,

        "roi_pct":
            p.roi_pct,

        "renewable_pct":
            p.renewable_pct,

        "green_cover_pct":
            p.green_cover_pct,

        "citizen_acceptance":
            p.citizen_acceptance,

        "implementation_difficulty":
            p.implementation_difficulty,

        "disaster_resilience":
            p.disaster_resilience,

        "rank":
            p.rank,

        "score":
            p.score,

        "from_prompt":
            p.from_prompt,

        # Additive (integration): present for policies generated via
        # the Copilot -> structured_requirement -> Policy Engine V2
        # flow, so the frontend can request the richer V2 impact/
        # trade-off/agent data for them. Null for pre-existing policies.
        "source": p.source,
        "strategy": p.strategy,
        "feasible": p.feasible,

        # Additive: V2 card data read from the persisted snapshot (same
        # numbers the detail view shows). Heuristic fields above are
        # flagged so the UI never presents them as predictions.
        "card": snapshot.get("card"),
        "ranking": snapshot.get("ranking"),
        "feasibility": snapshot.get("feasibility"),
        "objective": snapshot.get("objective"),
        "target_status": snapshot.get("target_status"),
        "primary_impact": snapshot.get("primary_impact"),
        "interventions_v2": snapshot.get("interventions"),
        "intervention_details": intervention_details,
        "heuristic_fields": (
            ["jobs_created", "roi_pct", "citizen_acceptance", "score"]
            if p.source == "v2" else []
        ),
    }


# ============================================================
# RESOLVE INTERVENTIONS
# ============================================================

def _resolve_interventions(
    raw_interventions: Any,
    budget_crore: Optional[float] = None,
    target_pct: Optional[float] = None,
) -> Dict[str, float]:

    if not raw_interventions:
        return {}

    resolved_keys = []
    priorities = {}

    # --------------------------------------------------------
    # Structured list:
    #
    # [
    #   {
    #       "type": "solar_expansion",
    #       "priority": "high"
    #   }
    # ]
    # --------------------------------------------------------

    if isinstance(
        raw_interventions,
        list
    ):

        items = raw_interventions

    # --------------------------------------------------------
    # Dictionary:
    #
    # {
    #     "solar_expansion": 50,
    #     "ev_adoption": 30
    # }
    # --------------------------------------------------------

    elif isinstance(
        raw_interventions,
        dict
    ):

        items = []

        for key, value in (
            raw_interventions.items()
        ):

            # Structured dictionary entry
            if isinstance(
                value,
                dict
            ):

                items.append(
                    {
                        "type": (
                            value.get("type")
                            or key
                        ),
                        "priority":
                            value.get(
                                "priority",
                                "medium"
                            ),
                    }
                )

            else:

                items.append(
                    {
                        "type": key,
                        "priority": "medium",
                    }
                )

    else:

        return {}

    # --------------------------------------------------------
    # Normalize
    # --------------------------------------------------------

    for item in items:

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
            continue

        if canonical not in resolved_keys:

            resolved_keys.append(
                canonical
            )

        if priority not in {
            "high",
            "medium",
            "low",
        }:

            priority = "medium"

        priorities[canonical] = (
            priority
        )

    if not resolved_keys:
        return {}

    # --------------------------------------------------------
    # Deterministic intensity allocation
    # --------------------------------------------------------

    return allocate_intervention_intensities(
        resolved_keys,
        budget_crore=budget_crore,
        target_pct=target_pct,
        priorities=priorities,
    )


# ============================================================
# GENERATE POLICIES
# ============================================================

@router.post("/generate")
def generate(
    req: schemas.PolicyGenerateRequest,
    db: Session = Depends(get_db)
):

    # --------------------------------------------------------
    # 1. Find scenario
    # --------------------------------------------------------

    scenario = (
        db.query(models.Scenario)
        .filter(
            models.Scenario.id
            == req.scenario_id
        )
        .first()
    )

    if not scenario:

        raise HTTPException(
            status_code=404,
            detail="Scenario not found"
        )

    # --------------------------------------------------------
    # 2. Validate count
    # --------------------------------------------------------

    if req.count < 1:

        raise HTTPException(
            status_code=400,
            detail="count must be at least 1"
        )

    # --------------------------------------------------------
    # 3. Delete previous generated policies.
    # --------------------------------------------------------

    db.query(
        models.Policy
    ).filter(
        models.Policy.scenario_id
        == scenario.id
    ).delete(
        synchronize_session=False
    )

    db.flush()

    # --------------------------------------------------------
    # 4. Scenario constraints
    # --------------------------------------------------------

    target_pct = getattr(
        scenario,
        "target_pct",
        None
    )

    budget_crore = getattr(
        scenario,
        "budget_crore",
        None
    )

    # --------------------------------------------------------
    # 5. Build custom user policy
    # --------------------------------------------------------

    prompt_interventions = None
    prompt_label = None
    prompt_description = None

    # --------------------------------------------------------
    # CASE A:
    # Direct prompt supplied to /generate
    # --------------------------------------------------------

    if req.prompt:

        parsed = parse_message(
            req.prompt
        )

        parsed_target = parsed.get(
            "target"
        )

        parsed_budget = parsed.get(
            "budget"
        )

        if parsed_target is not None:

            target_pct = parsed_target

        if parsed_budget is not None:

            budget_crore = parsed_budget

        raw_interventions = parsed.get(
            "suggested_interventions",
            {}
        )

        prompt_interventions = (
            _resolve_interventions(
                raw_interventions,
                budget_crore=budget_crore,
                target_pct=target_pct,
            )
        )

        prompt_label = (
            f'Strategy for: '
            f'"{req.prompt[:60]}'
            f'{"…" if len(req.prompt) > 60 else ""}"'
        )

        prompt_description = (
            describe_custom_policy(
                prompt_interventions or {},
                target_pct=target_pct,
                budget_crore=budget_crore,
                goal_label=getattr(
                    scenario,
                    "goal",
                    None
                ),
            )
        )

    # --------------------------------------------------------
    # CASE B:
    # Scenario contains user interventions
    # --------------------------------------------------------

    elif scenario.interventions:

        prompt_interventions = (
            _resolve_interventions(
                scenario.interventions,
                budget_crore=budget_crore,
                target_pct=target_pct,
            )
        )

        if prompt_interventions:

            prompt_label = (
                f"Your Custom Policy "
                f"({scenario.goal})"
                if scenario.goal
                else "Your Custom Policy"
            )

            prompt_description = (
                describe_custom_policy(
                    prompt_interventions,
                    target_pct=target_pct,
                    budget_crore=budget_crore,
                    goal_label=scenario.goal,
                )
            )

    # --------------------------------------------------------
    # 6. Generate policies
    # --------------------------------------------------------

    generated = generate_policies(

        start_year=scenario.start_year,

        end_year=scenario.end_year,

        budget_crore=budget_crore,

        target_pct=target_pct,

        count=req.count,

        priority="balanced",

        prompt_interventions=
            prompt_interventions,

        prompt_label=
            prompt_label,

        prompt_description=
            prompt_description,
    )

    # --------------------------------------------------------
    # 7. Store in DB
    # --------------------------------------------------------

    out = []

    for p in generated:

        policy = models.Policy(

            scenario_id=scenario.id,

            name=p["name"],

            description=p[
                "description"
            ],

            interventions=p[
                "interventions"
            ],

            cost_crore=p[
                "cost_crore"
            ],

            co2_reduction_pct=p[
                "co2_reduction_pct"
            ],

            aqi_impact=p[
                "aqi_impact"
            ],

            water_impact_pct=p[
                "water_impact_pct"
            ],

            jobs_created=p[
                "jobs_created"
            ],

            gdp_impact_pct=p[
                "gdp_impact_pct"
            ],

            roi_pct=p[
                "roi_pct"
            ],

            renewable_pct=p[
                "renewable_pct"
            ],

            green_cover_pct=p[
                "green_cover_pct"
            ],

            citizen_acceptance=p[
                "citizen_acceptance"
            ],

            implementation_difficulty=p[
                "implementation_difficulty"
            ],

            disaster_resilience=p[
                "disaster_resilience"
            ],

            rank=p[
                "rank"
            ],

            score=p[
                "score"
            ],

            from_prompt=p.get(
                "from_prompt",
                False
            ),
        )

        db.add(
            policy
        )

        db.flush()

        out.append(
            _policy_out(policy)
        )

    db.commit()

    return out


# ============================================================
# OPTIMIZE
# ============================================================

@router.post("/optimize")
def optimize(
    req: schemas.PolicyOptimizeRequest,
    db: Session = Depends(get_db)
):

    # --------------------------------------------------------
    # 1. Find scenario
    # --------------------------------------------------------

    scenario = (
        db.query(models.Scenario)
        .filter(
            models.Scenario.id
            == req.scenario_id
        )
        .first()
    )

    if not scenario:

        raise HTTPException(
            status_code=404,
            detail="Scenario not found"
        )

    # --------------------------------------------------------
    # 2. Find policies
    # --------------------------------------------------------

    policies = (
        db.query(models.Policy)
        .filter(
            models.Policy.scenario_id
            == req.scenario_id
        )
        .all()
    )

    if not policies:

        raise HTTPException(
            status_code=404,
            detail=(
                "No policies found for scenario; "
                "generate first"
            )
        )

    budget_crore = getattr(
        scenario,
        "budget_crore",
        None
    )

    # --------------------------------------------------------
    # 3. Re-score
    # --------------------------------------------------------

    scored = []

    for policy in policies:

        policy_dict = _policy_out(
            policy
        )

        cost = float(
            policy_dict.get(
                "cost_crore",
                0
            )
            or 0
        )

        over_budget = (
            budget_crore is not None
            and cost > float(
                budget_crore
            )
        )

        policy_dict[
            "over_budget"
        ] = over_budget

        new_score = score_policy(
            policy_dict,
            req.priority
        )

        policy.score = (
            new_score
        )

        scored.append(
            policy
        )

    # --------------------------------------------------------
    # 4. Rank
    # --------------------------------------------------------

    scored.sort(
        key=lambda p: (
            p.score or 0
        ),
        reverse=True
    )

    for index, policy in enumerate(
        scored
    ):

        policy.rank = (
            index + 1
        )

    db.commit()

    return [
        _policy_out(policy)
        for policy in scored
    ]


# ============================================================
# LIST POLICIES FOR SCENARIO
# ============================================================

@router.get(
    "/scenario/{scenario_id}"
)
def list_by_scenario(
    scenario_id: str,
    db: Session = Depends(get_db)
):

    policies = (
        db.query(models.Policy)
        .filter(
            models.Policy.scenario_id
            == scenario_id
        )
        .order_by(
            models.Policy.rank
        )
        .all()
    )

    return [
        _policy_out(policy)
        for policy in policies
    ]


# ============================================================
# GET SINGLE POLICY
# ============================================================

@router.get("/city/{city_id}")
def get_city_policies(city_id: str, db: Session = Depends(get_db)) -> list:
    if not db.query(models.City).filter(models.City.id == city_id).first():
        raise HTTPException(status_code=404, detail="City not found")
    policies = (
        db.query(models.Policy)
        .join(models.Scenario, models.Policy.scenario_id == models.Scenario.id)
        .filter(models.Scenario.city_id == city_id)
        .order_by(models.Policy.rank, models.Policy.name)
        .all()
    )
    return [_policy_out(policy) for policy in policies]


@router.get(
    "/{policy_id}"
)
def get_policy(
    policy_id: str,
    db: Session = Depends(get_db)
):

    policy = (
        db.query(models.Policy)
        .filter(
            models.Policy.id
            == policy_id
        )
        .first()
    )

    if not policy:

        raise HTTPException(
            status_code=404,
            detail="Policy not found"
        )

    return _policy_out(
        policy
    )