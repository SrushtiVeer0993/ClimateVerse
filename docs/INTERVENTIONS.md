# ClimateVerse — Intervention Registry Reference

Auto-summarized from `backend/app/climate_knowledge/interventions_data.py` (the source of truth — regenerate this table from there if it changes). Every coefficient and cost figure is a documented `model_assumption`, not a scientifically validated number. See `docs/POLICY_ENGINE_V2.md` for how these are used.


## Renewable Energy (`renewable_energy`)

### `solar_expansion` — Solar Expansion

Utility-scale and rooftop solar photovoltaic capacity addition.

- **Unit:** MW_installed
- **Range:** 0 – 3,000
- **Cost:** ₹4.0 crore per unit (model_assumption)
- **Aliases:** solar, solar_power, rooftop_solar, solar_energy
- **Simulation module:** `energy`
- **Impacts:**
  - `renewable_pct` ↑ 0.01 %/MW (primary)
  - `co2_mt` ↓ 0.0015 Mt/MW/year
  - `aqi` ↓ 0.01 AQI points/MW

### `wind_energy` — Wind Energy

Onshore wind generation capacity addition.

- **Unit:** MW_installed
- **Range:** 0 – 2,000
- **Cost:** ₹6.0 crore per unit (model_assumption)
- **Aliases:** wind, wind_power, wind_farm
- **Simulation module:** `energy`
- **Impacts:**
  - `renewable_pct` ↑ 0.012 %/MW (primary)
  - `co2_mt` ↓ 0.0018 Mt/MW/year

### `battery_storage` — Battery Storage

Grid-scale battery storage enabling higher renewable penetration.

- **Unit:** MWh_capacity
- **Range:** 0 – 5,000
- **Cost:** ₹3.0 crore per unit (model_assumption)
- **Aliases:** battery, storage, grid_storage
- **Simulation module:** `energy`
- **Impacts:**
  - `renewable_pct` ↑ 0.004 %/MWh (primary)
  - `energy_demand` ↓ 0.001 GWh/MWh (peak shaving)


## Sustainable Transport (`sustainable_transport`)

### `ev_adoption` — EV Adoption

Electric vehicle adoption incentives/infrastructure.

- **Unit:** number_of_vehicles
- **Range:** 0 – 500,000
- **Cost:** ₹0.012 crore per unit (model_assumption)
- **Aliases:** ev, electric_vehicles, electric_vehicle
- **Simulation module:** `transport`
- **Impacts:**
  - `transport_emissions` ↓ 4e-06 Mt/vehicle/year (primary)
  - `co2_mt` ↓ 4e-06 Mt/vehicle/year
  - `aqi` ↓ 3e-05 AQI points/vehicle

### `public_transport` — Public Transport Expansion

Bus fleet expansion (electric or CNG) for mass transit.

- **Unit:** buses_added
- **Range:** 0 – 5,000
- **Cost:** ₹1.2 crore per unit (model_assumption)
- **Aliases:** buses, bus_fleet, bus_expansion
- **Simulation module:** `transport`
- **Impacts:**
  - `transport_emissions` ↓ 0.0006 Mt/bus/year (primary)
  - `co2_mt` ↓ 0.0006 Mt/bus/year
  - `aqi` ↓ 0.01 AQI points/bus

### `metro_expansion` — Metro Expansion

New metro/rail rapid-transit line length.

- **Unit:** km_added
- **Range:** 0 – 150
- **Cost:** ₹350.0 crore per unit (model_assumption)
- **Aliases:** metro, metro_rail, rail_expansion
- **Simulation module:** `transport`
- **Impacts:**
  - `transport_emissions` ↓ 0.02 Mt/km/year (primary)
  - `co2_mt` ↓ 0.02 Mt/km/year
  - `aqi` ↓ 0.3 AQI points/km


## Forestry (`forestry`)

### `forest_protection` — Forest Protection

Legal/enforcement protection of existing forest from clearing.

- **Unit:** hectares_protected
- **Range:** 0 – 50,000
- **Cost:** ₹0.05 crore per unit (model_assumption)
- **Aliases:** protect_forest, forest_conservation
- **Simulation module:** `forestry`
- **Impacts:**
  - `forest_loss_ha` ↓ 0.8 ha loss avoided/ha protected/year (primary)
  - `forest_cover_pct` ↑ 2e-05 %/ha
  - `biodiversity_index` ↑ 0.0015 index points/ha
  - `carbon_sequestration` ↑ 3e-05 Mt/ha/year
  - `water_availability_pct` ↑ 0.0005 %/ha (watershed protection)

### `reforestation` — Reforestation

Active planting/restoration of forest on degraded or open land.

- **Unit:** hectares_restored
- **Range:** 0 – 30,000
- **Cost:** ₹0.08 crore per unit (model_assumption)
- **Aliases:** afforestation, tree_plantation, forest_restoration
- **Simulation module:** `forestry`
- **Impacts:**
  - `forest_cover_pct` ↑ 3e-05 %/ha (primary)
  - `carbon_sequestration` ↑ 4e-05 Mt/ha/year
  - `biodiversity_index` ↑ 0.002 index points/ha
  - `water_availability_pct` ↑ 0.0006 %/ha

### `forest_fire_prevention` — Forest Fire Prevention

Firebreaks, early-warning and rapid-response coverage for forest fires.

- **Unit:** hectares_covered
- **Range:** 0 – 40,000
- **Cost:** ₹0.03 crore per unit (model_assumption)
- **Aliases:** fire_prevention, forest_fire_management
- **Simulation module:** `forestry`
- **Impacts:**
  - `forest_loss_ha` ↓ 0.3 ha loss avoided/ha covered/year (primary)
  - `carbon_sequestration` ↑ 1e-05 Mt/ha/year
  - `biodiversity_index` ↑ 0.0008 index points/ha


## Water Security (`water_security`)

### `rainwater_harvesting` — Rainwater Harvesting

Rainwater capture/storage capacity addition.

- **Unit:** million_litres_per_year
- **Range:** 0 – 20,000
- **Cost:** ₹0.15 crore per unit (model_assumption)
- **Aliases:** rainwater, water_harvesting
- **Simulation module:** `water`
- **Impacts:**
  - `water_availability_pct` ↑ 0.0008 %/ML/year (primary)
  - `groundwater_level` ↑ 0.0004 index points/ML/year
  - `drought_risk` ↓ 0.0003 index points/ML/year

### `wastewater_recycling` — Wastewater Recycling

Treated wastewater reuse capacity addition.

- **Unit:** million_litres_per_year
- **Range:** 0 – 20,000
- **Cost:** ₹0.25 crore per unit (model_assumption)
- **Aliases:** water_recycling, wastewater_treatment
- **Simulation module:** `water`
- **Impacts:**
  - `water_availability_pct` ↑ 0.0009 %/ML/year (primary)
  - `groundwater_level` ↑ 0.0002 index points/ML/year

### `smart_irrigation` — Smart Irrigation

Efficient/metered irrigation coverage for agricultural land.

- **Unit:** hectares_covered
- **Range:** 0 – 20,000
- **Cost:** ₹0.06 crore per unit (model_assumption)
- **Aliases:** irrigation, drip_irrigation
- **Simulation module:** `water`
- **Impacts:**
  - `water_availability_pct` ↑ 0.0004 %/ha (primary)
  - `groundwater_level` ↑ 0.0003 index points/ha
  - `drought_risk` ↓ 0.0004 index points/ha


## Urban Heat (`urban_heat`)

### `urban_tree_planting` — Urban Tree Planting

Street/park tree planting for shade and cooling within the city.

- **Unit:** trees_planted
- **Range:** 0 – 2,000,000
- **Cost:** ₹0.00015 crore per unit (model_assumption)
- **Aliases:** urban_trees, street_trees, green_cover
- **Simulation module:** `urban_heat`
- **Impacts:**
  - `temperature_c` ↓ 1.5e-06 °C/tree (primary)
  - `heat_risk` ↓ 2e-06 index points/tree
  - `aqi` ↓ 4e-06 AQI points/tree
  - `biodiversity_index` ↑ 8e-07 index points/tree

### `cool_roofs` — Cool Roofs

Reflective/high-albedo roof coating to reduce urban heat absorption.

- **Unit:** square_metres_covered
- **Range:** 0 – 20,000,000
- **Cost:** ₹0.0006 crore per unit (model_assumption)
- **Aliases:** reflective_roofs, green_roofs
- **Simulation module:** `urban_heat`
- **Impacts:**
  - `temperature_c` ↓ 1.2e-07 °C/m² (primary)
  - `heat_risk` ↓ 3e-07 index points/m²
  - `energy_demand` ↓ 2e-05 GWh/m² (cooling demand)


## Waste Management (`waste_management`)

### `waste_segregation` — Waste Segregation

Household-level source segregation program rollout.

- **Unit:** households_covered
- **Range:** 0 – 1,500,000
- **Cost:** ₹8e-05 crore per unit (model_assumption)
- **Aliases:** segregation, source_segregation
- **Simulation module:** `waste`
- **Impacts:**
  - `waste_tonnes` ↓ 0.05 tonnes/year/household (primary)

### `recycling` — Recycling Capacity

Material recovery/recycling facility capacity addition.

- **Unit:** tonnes_per_year
- **Range:** 0 – 500,000
- **Cost:** ₹0.004 crore per unit (model_assumption)
- **Aliases:** recycling_capacity, material_recovery
- **Simulation module:** `waste`
- **Impacts:**
  - `waste_tonnes` ↓ 1.0 tonnes processed/tonne capacity/year (primary)
  - `co2_mt` ↓ 2e-06 Mt/tonne capacity/year (avoided landfill methane)


## Biodiversity (`biodiversity`)

### `habitat_restoration` — Habitat Restoration

Restoration of degraded natural habitat (wetlands, grasslands, scrub).

- **Unit:** hectares_restored
- **Range:** 0 – 15,000
- **Cost:** ₹0.1 crore per unit (model_assumption)
- **Aliases:** wetland_restoration, ecosystem_restoration
- **Simulation module:** `biodiversity`
- **Impacts:**
  - `biodiversity_index` ↑ 0.004 index points/ha (primary)
  - `forest_cover_pct` ↑ 1e-05 %/ha
  - `carbon_sequestration` ↑ 2e-05 Mt/ha/year

### `protected_areas` — Protected Areas

Legally designated protected/conservation area coverage.

- **Unit:** hectares_protected
- **Range:** 0 – 30,000
- **Cost:** ₹0.02 crore per unit (model_assumption)
- **Aliases:** conservation_area, wildlife_sanctuary
- **Simulation module:** `biodiversity`
- **Impacts:**
  - `biodiversity_index` ↑ 0.003 index points/ha (primary)
  - `forest_loss_ha` ↓ 0.1 ha/ha protected/year


## Disaster Risk (`disaster_risk`)

### `flood_management` — Flood Management Infrastructure

Drainage upgrades, embankments and flood-control infrastructure.

- **Unit:** km_infrastructure
- **Range:** 0 – 500
- **Cost:** ₹8.0 crore per unit (model_assumption)
- **Aliases:** flood_control, drainage_upgrade
- **Simulation module:** `disasters`
- **Impacts:**
  - `flood_risk` ↓ 0.08 index points/km (primary)
  - `water_availability_pct` ↑ 0.0002 %/km (better retention)

### `heat_action_plan` — Heat Action Plan

Cooling centers, early-warning systems and outreach for heat-risk population.

- **Unit:** population_covered
- **Range:** 0 – 5,000,000
- **Cost:** ₹4e-05 crore per unit (model_assumption)
- **Aliases:** heat_plan, cooling_centers
- **Simulation module:** `disasters`
- **Impacts:**
  - `heat_risk` ↓ 6e-06 index points/person covered (primary)
