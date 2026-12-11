from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app import models

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/{scenario_id}")
def get_dashboard(scenario_id: str, db: Session = Depends(get_db)):
    scenario = db.query(models.Scenario).filter(models.Scenario.id == scenario_id).first()
    if not scenario:
        raise HTTPException(status_code=404, detail="Scenario not found")

    city = db.query(models.City).filter(models.City.id == scenario.city_id).first()
    policies = db.query(models.Policy).filter(models.Policy.scenario_id == scenario_id)\
        .order_by(models.Policy.rank).all()

    return {
        "scenario": {"id": scenario.id, "name": scenario.name, "goal": scenario.goal,
                      "start_year": scenario.start_year, "end_year": scenario.end_year,
                      "budget_crore": scenario.budget_crore},
        "city": {"id": city.id, "name": city.name, "population": city.population,
                 "is_demo_data": city.is_demo_data} if city else None,
        "policies": [{"id": p.id, "name": p.name, "score": p.score, "rank": p.rank,
                       "cost_crore": p.cost_crore, "co2_reduction_pct": p.co2_reduction_pct}
                      for p in policies],
    }
