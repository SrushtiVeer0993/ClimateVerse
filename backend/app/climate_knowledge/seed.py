"""
Seeds the database-backed climate knowledge tables (ClimateDomain,
Indicator, Intervention, InterventionImpact, ModelAssumption) from the
Python registry modules in this package.

Idempotent and additive/refreshing: safe to call on every startup.
Existing demo rows (is_demo_data=True) are upserted to match the
current registry; nothing belonging to a real configured data source
is touched.
"""
from app.database import SessionLocal, engine, Base
from app import models
from app.climate_knowledge.domains import CLIMATE_DOMAINS
from app.climate_knowledge.indicators import INDICATOR_REGISTRY, indicators_for_domain
from app.climate_knowledge.interventions_data import (
    INTERVENTION_REGISTRY,
    interventions_for_domain,
)


def seed_climate_knowledge() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        # --------------------------------------------------------
        # Indicators
        # --------------------------------------------------------
        for indicator_id, definition in INDICATOR_REGISTRY.items():
            row = db.get(models.Indicator, indicator_id)
            if row is None:
                row = models.Indicator(id=indicator_id)
                db.add(row)
            row.name = definition["name"]
            row.unit = definition["unit"]
            row.description = definition["description"]
            row.direction = definition["direction"]
            row.domain = definition["domain"]
            row.is_demo_data = True

        # --------------------------------------------------------
        # Interventions
        # --------------------------------------------------------
        for intervention_id, definition in INTERVENTION_REGISTRY.items():
            row = db.get(models.Intervention, intervention_id)
            if row is None:
                row = models.Intervention(id=intervention_id)
                db.add(row)
            row.name = definition["name"]
            row.domain_id = definition["domain"]
            row.description = definition["description"]
            row.implementation_unit = definition["implementation_unit"]
            row.min_quantity = definition["min_quantity"]
            row.max_quantity = definition["max_quantity"]
            row.enabled = True
            row.aliases = list(definition["aliases"])
            row.simulation_module = definition["simulation_module"]
            row.assumption_metadata = {
                "cost_per_unit_crore": definition["cost_per_unit_crore"],
                "cost_source_type": definition["cost_source_type"],
            }
            row.is_demo_data = True

        db.flush()

        # Replace this intervention's impact rows wholesale on every
        # seed run so the DB never drifts from the registry (the
        # registry, not the DB, is authoritative for demo data).
        db.query(models.InterventionImpact).filter(
            models.InterventionImpact.intervention_id.in_(
                list(INTERVENTION_REGISTRY.keys())
            )
        ).delete(synchronize_session=False)

        for intervention_id, definition in INTERVENTION_REGISTRY.items():
            for impact in definition["impacts"]:
                db.add(
                    models.InterventionImpact(
                        intervention_id=intervention_id,
                        indicator_id=impact["indicator"],
                        effect_type=impact["effect_type"],
                        coefficient=impact["coefficient"],
                        coefficient_unit=impact["coefficient_unit"],
                        model_version="v1",
                        source_type=impact["source_type"],
                        source_reference="",
                        assumption_description=impact["description"],
                        is_primary_effect=impact["is_primary"],
                    )
                )

            db.query(models.ModelAssumption).filter(
                models.ModelAssumption.intervention_id == intervention_id,
                models.ModelAssumption.parameter == "cost_per_unit_crore",
            ).delete(synchronize_session=False)

            db.add(
                models.ModelAssumption(
                    parameter="cost_per_unit_crore",
                    value=definition["cost_per_unit_crore"],
                    unit=f"INR crore per {definition['implementation_unit']}",
                    source_type=definition["cost_source_type"],
                    source_reference="",
                    description=(
                        "Prototype cost assumption used to convert budget into "
                        "a maximum feasible implementation quantity."
                    ),
                    intervention_id=intervention_id,
                )
            )

        # --------------------------------------------------------
        # Domains (derived indicator/intervention lists)
        # --------------------------------------------------------
        for domain_id, definition in CLIMATE_DOMAINS.items():
            row = db.get(models.ClimateDomain, domain_id)
            if row is None:
                row = models.ClimateDomain(id=domain_id)
                db.add(row)
            row.name = definition["name"]
            row.description = definition["description"]
            row.indicators = indicators_for_domain(domain_id)
            row.interventions = interventions_for_domain(domain_id)
            row.is_demo_data = True

        db.commit()
    finally:
        db.close()
