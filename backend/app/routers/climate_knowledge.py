from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app import models

router = APIRouter(tags=["climate-knowledge"])


@router.get("/api/domains")
def list_domains(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    rows = db.query(models.ClimateDomain).order_by(models.ClimateDomain.id).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "description": r.description,
            "indicators": r.indicators or [],
            "interventions": r.interventions or [],
        }
        for r in rows
    ]


@router.get("/api/indicators")
def list_indicators(
    domain: Optional[str] = None,
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    query = db.query(models.Indicator)
    if domain:
        query = query.filter(models.Indicator.domain == domain)
    rows = query.order_by(models.Indicator.id).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "unit": r.unit,
            "description": r.description,
            "direction": r.direction,
            "domain": r.domain,
        }
        for r in rows
    ]


@router.get("/api/interventions")
def list_interventions(
    domain: Optional[str] = None,
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    query = db.query(models.Intervention).filter(models.Intervention.enabled.is_(True))
    if domain:
        query = query.filter(models.Intervention.domain_id == domain)
    rows = query.order_by(models.Intervention.id).all()

    result = []
    for r in rows:
        impacts = (
            db.query(models.InterventionImpact)
            .filter(models.InterventionImpact.intervention_id == r.id)
            .all()
        )
        result.append(
            {
                "id": r.id,
                "name": r.name,
                "domain": r.domain_id,
                "description": r.description,
                "implementation_unit": r.implementation_unit,
                "min_quantity": r.min_quantity,
                "max_quantity": r.max_quantity,
                "aliases": r.aliases or [],
                "cost_per_unit_crore": (r.assumption_metadata or {}).get(
                    "cost_per_unit_crore"
                ),
                "cost_source_type": (r.assumption_metadata or {}).get(
                    "cost_source_type", "model_assumption"
                ),
                "impacts": [
                    {
                        "indicator": i.indicator_id,
                        "effect_type": i.effect_type,
                        "coefficient": i.coefficient,
                        "coefficient_unit": i.coefficient_unit,
                        "is_primary": i.is_primary_effect,
                        "source_type": i.source_type,
                        "description": i.assumption_description,
                    }
                    for i in impacts
                ],
            }
        )
    return result


@router.get("/api/interventions/{intervention_id}")
def get_intervention(intervention_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    r = db.get(models.Intervention, intervention_id)
    if r is None:
        raise HTTPException(status_code=404, detail="Intervention not found")
    impacts = (
        db.query(models.InterventionImpact)
        .filter(models.InterventionImpact.intervention_id == r.id)
        .all()
    )
    return {
        "id": r.id,
        "name": r.name,
        "domain": r.domain_id,
        "description": r.description,
        "implementation_unit": r.implementation_unit,
        "min_quantity": r.min_quantity,
        "max_quantity": r.max_quantity,
        "aliases": r.aliases or [],
        "cost_per_unit_crore": (r.assumption_metadata or {}).get("cost_per_unit_crore"),
        "cost_source_type": (r.assumption_metadata or {}).get(
            "cost_source_type", "model_assumption"
        ),
        "impacts": [
            {
                "indicator": i.indicator_id,
                "effect_type": i.effect_type,
                "coefficient": i.coefficient,
                "coefficient_unit": i.coefficient_unit,
                "is_primary": i.is_primary_effect,
                "source_type": i.source_type,
                "description": i.assumption_description,
            }
            for i in impacts
        ],
    }
