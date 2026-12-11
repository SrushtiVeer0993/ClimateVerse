"""Dynamic policy-to-3D mapping and existing-engine simulation integration."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_climateverse.db")
os.environ.setdefault("DEMO_MODE", "true")

from app.climate_knowledge import INDICATOR_REGISTRY, INTERVENTION_REGISTRY
from app.policy_engine import INTERVENTION_PROFILES
from app.geography import _features, _viewport
from app.policy_visualization import build_policy_visualization
from app.routers.digital_twin import build_policy_impact_timeline


def _policy(source="v2", interventions=None):
    return SimpleNamespace(
        id="policy-test",
        name="Policy test",
        description="A data-driven test policy.",
        cost_crore=25,
        source=source,
        interventions=interventions or {},
    )


def _scenario():
    return SimpleNamespace(
        start_year=2025,
        end_year=2030,
        deadline=2030,
        budget_crore=500,
        structured_requirement=None,
    )


def test_every_registered_intervention_maps_from_its_registry_impacts():
    allocations = [
        {"intervention_id": intervention_id, "quantity": 1, "unit": definition["implementation_unit"]}
        for intervention_id, definition in INTERVENTION_REGISTRY.items()
    ]
    visualization = build_policy_visualization(allocations)

    assert {item["id"] for item in visualization["interventions"]} == set(INTERVENTION_REGISTRY)
    assert all(item["supported"] for item in visualization["interventions"])
    assert all(item["indicator_ids"] for item in visualization["interventions"])
    assert all(item["visualization_status"] == "supported" for item in visualization["interventions"])
    assert visualization["spatial_data_available"] is False
    assert visualization["mode"] == "citywide_modeled_overlay"
    assert all(layer["representation"] == "citywide_modeled_impact" for layer in visualization["layers"])
    assert all(layer["geographic_level"] == "city" for layer in visualization["layers"])


def test_all_legacy_profiles_get_a_generic_domain_visual_mapping():
    allocations = [{"intervention_id": key, "quantity": 25} for key in INTERVENTION_PROFILES]
    visualization = build_policy_visualization(allocations, legacy=True)

    assert {item["id"] for item in visualization["interventions"]} == set(INTERVENTION_PROFILES)
    assert all(item["supported"] for item in visualization["interventions"])
    assert all(item["visualization_status"] == "supported" for item in visualization["interventions"])
    assert all(item["visual"]["element"] for item in visualization["interventions"])


def test_unknown_intervention_has_explicit_unsupported_status_without_invented_metrics():
    visualization = build_policy_visualization([{"intervention_id": "future_unknown_action", "quantity": 10}])
    intervention = visualization["interventions"][0]

    assert intervention["supported"] is False
    assert intervention["visual"]["label"] == "City systems"
    assert intervention["indicator_ids"] == []
    assert intervention["visualization_status"] == "unsupported"
    assert intervention["visual_effects"] == []
    assert visualization["layers"] == []


def test_visual_effect_mappings_are_explicit_and_never_claim_city_aggregates_are_spatial():
    allocations = [
        {"intervention_id": "solar_expansion", "quantity": 100},
        {"intervention_id": "rainwater_harvesting", "quantity": 100},
        {"intervention_id": "waste_segregation", "quantity": 1000},
    ]
    visualization = build_policy_visualization(allocations)
    interventions = {item["id"]: item for item in visualization["interventions"]}

    expected_types = {
        "solar_expansion": "rooftop_features",
        "rainwater_harvesting": "water_infrastructure",
        "waste_segregation": "waste_infrastructure",
    }
    for intervention_id, effect_type in expected_types.items():
        intervention = interventions[intervention_id]
        assert intervention["visualization_status"] == "supported"
        assert any(effect["type"] == effect_type for effect in intervention["visual_effects"])
        assert all(effect["spatial_data_available"] is False for effect in intervention["visual_effects"])
        assert all(effect["geographic_level"] == "city" for effect in intervention["visual_effects"])


def test_transport_emissions_uses_mapped_roads_without_claiming_project_locations():
    visualization = build_policy_visualization([
        {"intervention_id": "public_transport", "quantity": 100},
    ])
    intervention = next(item for item in visualization["interventions"] if item["id"] == "public_transport")
    effect = next(item for item in intervention["visual_effects"] if item["indicator_id"] == "transport_emissions")

    assert effect["type"] == "transport_infrastructure"
    assert effect["spatial_data_available"] is False
    assert effect["geographic_level"] == "city"


def test_ev_adoption_has_an_explicit_representative_charging_station_layer():
    visualization = build_policy_visualization([
        {"intervention_id": "ev_adoption", "quantity": 100, "unit": "number_of_vehicles"},
    ])
    intervention = next(item for item in visualization["interventions"] if item["id"] == "ev_adoption")
    effect = next(item for item in intervention["visual_effects"] if item["type"] == "transport_infrastructure")

    assert intervention["visualization_status"] == "supported"
    assert effect["spatial_data_available"] is False
    assert effect["geographic_level"] == "city"
    assert "no facility locations" in visualization["note"]


def test_single_and_combined_policies_use_simulation_outputs_for_yearly_metrics():
    solar = [{"intervention_id": "solar_expansion", "quantity": 100, "unit": "MW_installed", "cost_crore": 400}]
    waste = [{"intervention_id": "waste_segregation", "quantity": 1000, "unit": "households_covered", "cost_crore": 0.08}]
    combined = solar + waste

    solar_result = build_policy_impact_timeline(_policy(), _scenario(), solar, horizon_year=2030)
    waste_result = build_policy_impact_timeline(_policy(), _scenario(), waste, horizon_year=2030)
    combined_result = build_policy_impact_timeline(_policy(), _scenario(), combined, horizon_year=2030)

    solar_final = solar_result["timeline"][-1]["indicators"]
    waste_final = waste_result["timeline"][-1]["indicators"]
    combined_final = combined_result["timeline"][-1]["indicators"]
    assert solar_final["renewable_pct"]["changed"]
    assert waste_final["waste_tonnes"]["changed"]
    assert "solar_expansion" in {item["id"] for item in combined_result["visualization"]["interventions"]}
    assert "waste_segregation" in {item["id"] for item in combined_result["visualization"]["interventions"]}
    assert {"renewable_pct", "waste_tonnes"} <= set(combined_final)
    assert combined_result["timeline"][-1]["year"] == 2030
    assert combined_result["spatial_data_available"] is False
    solar_buildout = [
        row["implementation"][0] for row in solar_result["timeline"]
    ]
    assert solar_buildout[0]["cumulative_quantity"] == 0
    assert solar_buildout[2]["cumulative_quantity"] == 40
    assert solar_buildout[2]["annual_quantity"] == 20
    assert solar_buildout[-1]["cumulative_quantity"] == 100


def test_legacy_simulator_metrics_are_compared_to_its_no_policy_baseline():
    legacy_policy = _policy("legacy", {"solar_expansion": 70, "rainwater_harvesting": 40})
    result = build_policy_impact_timeline(legacy_policy, _scenario(), [], horizon_year=2030)
    final = result["timeline"][-1]["indicators"]

    assert result["source"] == "legacy_simulation"
    assert final["renewable_pct"]["projected"] != final["renewable_pct"]["baseline"]
    assert final["water_availability_pct"]["projected"] != final["water_availability_pct"]["baseline"]
    assert result["visualization"]["interventions"][0]["visualization_status"] == "supported"
    assert result["visualization"]["interventions"][0]["visual_effects"][0]["spatial_data_available"] is False
    assert all(not row["implementation"] for row in result["timeline"])


def test_three_intervention_domains_have_real_annual_policy_differences():
    cases = [
        ("energy", [{"intervention_id": "solar_expansion", "quantity": 100, "unit": "MW_installed"}], "renewable_pct", "rooftop_features"),
        ("water", [{"intervention_id": "rainwater_harvesting", "quantity": 100, "unit": "households_covered"}], "water_availability_pct", "water_infrastructure"),
        ("waste", [{"intervention_id": "waste_segregation", "quantity": 1000, "unit": "households_covered"}], "waste_tonnes", "waste_infrastructure"),
    ]

    for domain, allocations, indicator_id, visual_effect_type in cases:
        result = build_policy_impact_timeline(_policy(), _scenario(), allocations, horizon_year=2030)
        indicator_values = [
            row["indicators"].get(indicator_id)
            for row in result["timeline"]
        ]

        assert any(value and value["changed"] for value in indicator_values), domain
        assert any(layer["domain"] in {
            "renewable_energy" if domain == "energy" else
            "water_security" if domain == "water" else
            "waste_management"
        } for layer in result["visualization"]["layers"]), domain
        mapped = next(
            item for item in result["visualization"]["interventions"]
            if item["id"] == allocations[0]["intervention_id"]
        )
        assert mapped["visualization_status"] == "supported"
        assert any(
            effect["indicator_id"] == indicator_id and effect["type"] == visual_effect_type
            for effect in mapped["visual_effects"]
        )
        assert all(
            value is None or value["delta"] == round(value["projected"] - value["baseline"], 6)
            for value in indicator_values
        )
        assert len({row["year"] for row in result["timeline"]}) == len(result["timeline"])


def test_future_simulation_returns_policy_deadline_budget_and_description():
    result = build_policy_impact_timeline(
        _policy(),
        _scenario(),
        [{"intervention_id": "solar_expansion", "quantity": 100, "unit": "MW_installed"}],
        horizon_year=2030,
    )

    assert result["policy_description"] == "A data-driven test policy."
    assert result["budget_crore"] == 500
    assert result["policy_cost_crore"] == 25
    assert result["deadline"] == 2030
    assert result["timeline"][0]["year"] == 2025
    assert result["timeline"][-1]["year"] == 2030


def test_solar_tree_and_public_transport_policies_keep_distinct_schedules_and_effects():
    cases = [
        ("solar", "solar_expansion", 100, "MW_installed", 400, "renewable_pct", "rooftop_features"),
        ("trees", "urban_tree_planting", 500_000, "trees_planted", 75, "temperature_c", "vegetation_coverage"),
        ("transit", "public_transport", 100, "buses_added", 120, "transport_emissions", "transport_infrastructure"),
    ]
    scenario = SimpleNamespace(
        start_year=2025,
        end_year=2040,
        deadline=2040,
        budget_crore=2_000,
        structured_requirement=None,
    )
    outcomes = {}

    for policy_id, intervention_id, quantity, unit, cost, indicator_id, visual_type in cases:
        policy = SimpleNamespace(
            id=policy_id,
            name=policy_id,
            description="Policy-specific integration test.",
            cost_crore=cost,
            source="v2",
            interventions={},
        )
        allocations = [{
            "intervention_id": intervention_id,
            "quantity": quantity,
            "unit": unit,
            "cost_crore": cost,
        }]
        result = build_policy_impact_timeline(policy, scenario, allocations, horizon_year=2040)
        rows = {row["year"]: row for row in result["timeline"]}
        implementation = [row["implementation"][0] for row in result["timeline"]]
        intervention = result["visualization"]["interventions"][0]

        assert result["policy_id"] == policy_id
        assert result["source"] == "simulation_v2"
        assert result["budget_crore"] == 2_000
        assert result["policy_cost_crore"] <= result["budget_crore"]
        assert result["deadline"] == 2040
        assert rows[2025]["indicators"][indicator_id]["baseline"] is not None
        assert rows[2025]["indicators"][indicator_id]["changed"] is False
        assert rows[2040]["indicators"][indicator_id]["changed"] is True
        assert intervention["id"] == intervention_id
        assert intervention["visualization_status"] == "supported"
        assert any(effect["type"] == visual_type for effect in intervention["visual_effects"])
        assert implementation[0]["cumulative_quantity"] == 0
        assert implementation[0]["annual_quantity"] == 0
        assert implementation[1]["annual_quantity"] == quantity / 15
        assert implementation[7]["cumulative_quantity"] == quantity * 7 / 15
        assert implementation[-1]["cumulative_quantity"] == quantity
        assert all(0 <= item["cumulative_quantity"] <= item["planned_quantity"] for item in implementation)
        assert all(item["annual_quantity"] >= 0 for item in implementation)
        outcomes[policy_id] = rows[2040]["indicators"][indicator_id]["delta"]

    assert outcomes["solar"] != outcomes["trees"]
    assert outcomes["trees"] != outcomes["transit"]
    assert outcomes["solar"] != outcomes["transit"]


def test_adding_a_new_registry_intervention_requires_no_visual_page_changes(monkeypatch):
    future_id = "future_clean_energy_test"
    future_definition = {
        "id": future_id,
        "name": "Future Clean Energy",
        "domain": "renewable_energy",
        "description": "Test extension using the existing energy simulator.",
        "implementation_unit": "MW_installed",
        "min_quantity": 0,
        "max_quantity": 10_000,
        "aliases": [],
        "simulation_module": "energy",
        "cost_per_unit_crore": 1,
        "cost_source_type": "model_assumption",
        "impacts": [{
            "indicator": "renewable_pct",
            "effect_type": "increases",
            "coefficient": 0.02,
            "coefficient_unit": "%/MW",
            "is_primary": True,
            "source_type": "model_assumption",
            "description": "Test assumption.",
        }],
    }
    monkeypatch.setitem(INTERVENTION_REGISTRY, future_id, future_definition)
    allocation = [{"intervention_id": future_id, "quantity": 100, "unit": "MW_installed"}]
    visualization = build_policy_visualization(allocation)
    result = build_policy_impact_timeline(_policy(), _scenario(), allocation, horizon_year=2030)

    assert visualization["interventions"][0]["supported"] is True
    assert visualization["interventions"][0]["indicator_ids"] == ["renewable_pct"]
    assert visualization["interventions"][0]["visualization_status"] == "supported"
    assert visualization["interventions"][0]["visual_effects"][0]["type"] == "rooftop_features"
    assert result["timeline"][-1]["indicators"]["renewable_pct"]["changed"] is True


def test_metric_mapping_only_exposes_registered_or_known_legacy_indicators():
    assert set(INDICATOR_REGISTRY) >= {"co2_mt", "aqi", "renewable_pct", "waste_tonnes"}


def test_osm_features_preserve_real_footprints_and_distinguish_height_quality():
    geometry = [
        {"lat": 18.52, "lon": 73.85},
        {"lat": 18.52, "lon": 73.851},
        {"lat": 18.521, "lon": 73.851},
        {"lat": 18.52, "lon": 73.85},
    ]
    features = _features([
        {"type": "way", "id": 10, "tags": {"building": "yes", "height": "12 m"}, "geometry": geometry},
        {"type": "way", "id": 11, "tags": {"building": "apartments", "building:levels": "4"}, "geometry": geometry},
        {"type": "way", "id": 12, "tags": {"building": "yes"}, "geometry": geometry},
        {"type": "way", "id": 13, "tags": {"highway": "residential"}, "geometry": geometry},
    ], "Pune")

    buildings = [feature for feature in features if feature["kind"] == "building"]
    assert buildings[0]["height_m"] == 12
    assert buildings[0]["height_source"] == "osm_height"
    assert buildings[1]["height_m"] == 12
    assert buildings[1]["height_source"] == "estimated_from_osm_levels"
    assert buildings[2]["height_m"] is None
    assert buildings[2]["height_source"] == "footprint_only"
    assert any(feature["kind"] == "road" for feature in features)


def test_osm_city_boundary_is_included_only_when_named_for_the_city():
    points = [{"lat": 18.5, "lon": 73.8}, {"lat": 18.6, "lon": 73.9}]
    features = _features([
        {
            "type": "relation",
            "id": 20,
            "tags": {"boundary": "administrative", "name": "Pune Municipal Corporation", "admin_level": "8"},
            "members": [{"type": "way", "ref": 21, "geometry": points}],
        },
        {
            "type": "relation",
            "id": 30,
            "tags": {"boundary": "administrative", "name": "Mumbai", "admin_level": "8"},
            "members": [{"type": "way", "ref": 31, "geometry": points}],
        },
    ], "Pune")

    assert len(features) == 1
    assert features[0]["kind"] == "boundary"
    assert features[0]["id"] == "relation/20/21"


def test_pune_viewport_uses_bounded_prototype_area_around_the_city_center():
    bounds = _viewport(18.5204, 73.8567)

    assert bounds["south"] < 18.5204 < bounds["north"]
    assert bounds["west"] < 73.8567 < bounds["east"]
    assert bounds["south"] == 18.511
    assert bounds["west"] == 73.846
    assert bounds["north"] == 18.528
    assert bounds["east"] == 73.866
