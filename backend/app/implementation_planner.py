"""
Implementation planner — turns a generated policy into HOW it could be implemented.

Responsibility boundary (see docs/POLICY_ENGINE_V2.md):

    requirement extraction  -> app/copilot.py
    policy generation/eval  -> app/policy_engine_v2.py
    implementation planning -> THIS module
    simulation/prediction   -> app/simulation_v2

Everything here is DERIVED from the selected policy's own interventions and
allocations (policy["allocations"] / policy["interventions"]) through one
playbook per intervention in the climate-knowledge registry — never one
generic template copied to every policy, and every item carries a `source`
naming the intervention (or "policy") it came from.

What this module deliberately does NOT do (spec section 20):
  * name real government schemes, subsidies, regulations or agencies —
    stakeholders are generic ROLES ("potential responsible stakeholder");
  * state probabilities or exact timelines — phase windows are illustrative
    estimates based on the selected intervention types;
  * invent costs — money figures are the cost model's allocations; the
    category split (implementation / infrastructure / ...) is a labelled
    illustrative ratio.

Ollama may add a checked plain-language explanation. Intervention-specific
playbooks remain the source for tasks, phases, costs, dates, stakeholders and KPIs.
"""
import json
import logging
import math
import re
from datetime import date
from typing import Any, Dict, List, Optional

from app.climate_knowledge import (
    BASELINE,
    INDICATOR_REGISTRY,
    INTERVENTION_REGISTRY,
    normalize_target_direction,
)

logger = logging.getLogger(__name__)

DEFAULT_HORIZON_YEARS = 10
PLAN_VERSION = 6
PLAN_DURATION_YEARS = {"quick": 2, "build": 4, "grow": 5, "ongoing": 3}
PHASE_SHARES = (0.10, 0.15, 0.15, 0.35, 0.25)  # illustrative split of the available time
PHASE_NAMES = (
    "Preparation and Baseline Assessment",
    "Infrastructure Setup",
    "Pilot Implementation",
    "Citywide Rollout",
    "Monitoring and Improvement",
)
COST_CATEGORIES = ("implementation", "infrastructure", "operations", "monitoring")

STAKEHOLDER_NOTE = (
    "Stakeholders are generic roles that could plausibly be responsible. Confirm the "
    "actual responsible bodies against the local governance structure before use."
)

# (role names reused so the same role is spelled identically across playbooks)
MUNICIPAL = "Municipal corporation / urban local body"
STATE = "State government (relevant sector department)"
DISCOM = "Electricity distribution company"
PCB = "Pollution control authority"
TRANSPORT = "Transport authority / public transport operator"
FOREST = "Forest and environment department"
WATER = "Water supply and sewerage utility"
WASTE = "Waste management / sanitation department"
DISASTER = "Disaster management authority"
PRIVATE = "Private operators and vendors"
CITIZENS = "Citizens and resident associations"
RESEARCH = "Research / academic institutions"
HEALTH = "Public health department"


def _pb(mechanism, plan, pilot, scale, stakeholders, infrastructure, technology, human,
        data, policy_actions, regulatory, public, kpis, risks, dependencies, split):
    return {
        "mechanism": mechanism,
        "activities": {"plan": plan, "pilot": pilot, "scale": scale},
        "stakeholders": stakeholders,
        "infrastructure": infrastructure,
        "technology": technology,
        "human_resources": human,
        "data": data,
        "policy_actions": policy_actions,
        "regulatory_actions": regulatory,
        "public_participation": public,
        "kpis": kpis,  # (name, unit|None -> implementation unit, frequency, data source)
        "risks": risks,  # (risk, mitigation)
        "dependencies": dependencies,
        "cost_split": dict(zip(COST_CATEGORIES, split)),
    }


PLAYBOOKS: Dict[str, Dict[str, Any]] = {
    "solar_expansion": _pb(
        "Adds solar generation capacity, raising the renewable share of electricity and displacing fossil generation (lower CO2 and local air pollutants).",
        ["Identify suitable rooftops and land parcels", "Run a solar resource and shading assessment", "Assess grid hosting capacity on candidate feeders"],
        ["Procure and install a pilot tranche of capacity", "Integrate pilot systems with the distribution grid", "Compare measured generation with the assessment"],
        ["Procure the remaining capacity competitively", "Install and connect in phases", "Commission systems and publish generation data"],
        [DISCOM, STATE, PRIVATE, CITIZENS],
        ["Rooftop and land sites", "Grid interconnection and metering points"],
        ["PV modules and inverters", "Generation monitoring / metering"],
        ["Project managers", "Electrical engineers", "Trained installers"],
        ["Solar irradiance data", "Feeder load and capacity data"],
        ["Design grid-connection / compensation arrangements for small generators", "Set siting and permitting guidance"],
        ["Comply with applicable grid-interconnection and electrical-safety standards"],
        ["Consult building owners and communities on hosting installations"],
        [("Installed solar capacity", None, "quarterly", "Installation records / distribution utility"),
         ("Solar energy generated", "MWh", "monthly", "Utility metering")],
        [("Grid hosting limits delay connections", "Complete the grid assessment in Phase 1 and stage additions"),
         ("Procurement cost exceeds the model's cost assumption", "Re-baseline cost after a market sounding in Phase 1")],
        ["Grid interconnection capacity and permitting"],
        (0.10, 0.70, 0.12, 0.08),
    ),
    "wind_energy": _pb(
        "Adds wind generation capacity, raising the renewable share and displacing fossil generation.",
        ["Assess wind resource at candidate sites", "Screen sites for land, environmental and aviation constraints", "Assess transmission access"],
        ["Install measurement masts or a pilot turbine group", "Connect the pilot to the grid", "Validate yield against assessments"],
        ["Procure turbines and balance-of-plant competitively", "Construct and connect in phases", "Commission and begin performance reporting"],
        [DISCOM, STATE, PRIVATE, FOREST],
        ["Turbine sites and access roads", "Transmission connection"],
        ["Wind turbines", "SCADA / performance monitoring"],
        ["Project managers", "Civil and electrical engineers", "Environmental specialists"],
        ["Wind speed measurements", "Land-use and habitat data"],
        ["Set siting and land-access guidance"],
        ["Environmental and land-use clearances as applicable"],
        ["Consult affected landowners and communities on siting"],
        [("Installed wind capacity", None, "quarterly", "Commissioning records"),
         ("Wind energy generated", "MWh", "monthly", "Utility metering")],
        [("Site yield lower than assumed", "Use on-site measurements before committing capacity"),
         ("Habitat or community objections delay siting", "Early screening and consultation in Phase 1")],
        ["Transmission availability", "Land access"],
        (0.10, 0.70, 0.12, 0.08),
    ),
    "battery_storage": _pb(
        "Adds storage so more variable renewable energy can be used and peak demand is smoothed.",
        ["Identify grid locations where storage adds most value", "Assess connection and safety requirements", "Define operating use cases (peak shifting, firming)"],
        ["Install and operate a pilot storage unit", "Test dispatch against the defined use cases"],
        ["Procure storage capacity in phases", "Integrate with renewable plants and the grid operator's dispatch"],
        [DISCOM, STATE, PRIVATE, RESEARCH],
        ["Storage sites with grid connection", "Fire-safety and cooling provisions"],
        ["Battery systems and power electronics", "Energy-management software"],
        ["Grid engineers", "Safety specialists"],
        ["Load profiles", "Renewable generation profiles"],
        ["Define how storage is compensated or dispatched"],
        ["Battery safety and grid-connection standards as applicable"],
        ["Share siting and safety information with nearby residents"],
        [("Installed storage capacity", None, "quarterly", "Commissioning records"),
         ("Peak demand shifted", "MWh", "monthly", "Grid operator data")],
        [("Safety incident or siting opposition", "Apply recognised safety standards; engage neighbours early"),
         ("Dispatch rules do not reward storage use", "Settle operating and compensation rules in Phase 1")],
        ["Grid operator dispatch arrangements"],
        (0.08, 0.72, 0.12, 0.08),
    ),
    "ev_adoption": _pb(
        "Shifts vehicles from fossil fuel to electricity, cutting tailpipe CO2 and local air pollutants; emissions benefit grows as the grid gets cleaner.",
        ["Assess EV adoption potential by vehicle segment", "Assess electricity demand and charging need by area", "Design adoption incentives within the allotted budget"],
        ["Launch a pilot incentive for a priority segment", "Electrify a pilot public or municipal fleet", "Deploy pilot charging points"],
        ["Scale incentives and charging deployment in phases", "Integrate incentive claims with vehicle registration data", "Expand fleet electrification"],
        [TRANSPORT, DISCOM, MUNICIPAL, PRIVATE, CITIZENS],
        ["Public and depot charging stations", "Distribution upgrades where charging load concentrates"],
        ["Charging hardware and payment/billing software", "Registration and incentive-tracking integration"],
        ["Programme managers", "Electrical engineers", "Fleet operators"],
        ["Vehicle registration data", "Charger utilisation and local feeder load"],
        ["Design EV adoption incentives", "Set charger siting and fleet-procurement guidance"],
        ["Charging safety and metering standards as applicable"],
        ["Run awareness and demonstration events", "Gather feedback from early adopters"],
        [("EVs added", None, "quarterly", "Vehicle registration data"),
         ("Public charging points installed", "points", "quarterly", "Charger operators / municipal records")],
        [("Charging availability lags adoption", "Sequence charger rollout ahead of incentives"),
         ("Added electricity demand strains local feeders", "Feeder-level demand assessment in Phase 1")],
        ["Electricity supply and distribution capacity"],
        (0.55, 0.30, 0.08, 0.07),
    ),
    "public_transport": _pb(
        "Adds bus capacity so more trips shift from private vehicles to shared transport, reducing vehicle-kilometres and emissions.",
        ["Analyse demand and optimise routes", "Identify corridors for bus priority", "Assess depot and charging/fuelling needs"],
        ["Introduce a pilot batch of buses on priority routes", "Trial service-frequency improvements", "Set up ridership counting"],
        ["Expand the fleet in phases", "Build out bus priority infrastructure", "Adjust routes using ridership data"],
        [TRANSPORT, MUNICIPAL, STATE, PRIVATE, CITIZENS],
        ["Bus depots and stops", "Bus priority lanes and signal priority"],
        ["Fleet management and passenger-information systems", "Electronic ticketing"],
        ["Transport planners", "Drivers and maintenance staff"],
        ["Origin-destination and ridership data", "Route performance data"],
        ["Define service-frequency and coverage goals"],
        ["Operator licensing and service standards as applicable"],
        ["Consult riders on routes and schedules"],
        [("Buses added", None, "quarterly", "Fleet records"),
         ("Daily public-transport ridership", "riders/day", "monthly", "Ticketing and counting systems")],
        [("Ridership does not rise as modelled", "Pilot routes first; revise routes using observed ridership"),
         ("Road space not available for priority lanes", "Agree corridor priorities with traffic authorities in Phase 1")],
        ["Road space and traffic management cooperation"],
        (0.60, 0.20, 0.15, 0.05),
    ),
    "metro_expansion": _pb(
        "Adds high-capacity rail so a share of trips moves from road vehicles to rail, reducing transport emissions over the long term.",
        ["Prepare alignment options and demand forecasts", "Run environmental and social impact assessment", "Establish funding and delivery arrangements"],
        ["Complete detailed design and approvals", "Start enabling works and a first construction package"],
        ["Construct in phases", "Test, certify and open sections progressively"],
        [STATE, MUNICIPAL, TRANSPORT, PRIVATE, CITIZENS],
        ["Rail corridor, stations and depots", "Traction power supply"],
        ["Rolling stock and signalling", "Ticketing integrated with other modes"],
        ["Rail engineers", "Project and contract managers", "Operations staff"],
        ["Travel demand surveys", "Geotechnical and land data"],
        ["Define integration with bus and other modes"],
        ["Safety certification and land-acquisition processes as applicable"],
        ["Consult affected residents and businesses on alignment and construction"],
        [("Rail length added", None, "quarterly", "Project progress reports"),
         ("Metro ridership", "riders/day", "monthly", "Ticketing system")],
        [("Construction delays and cost growth", "Phase packages; independent cost review at each stage gate"),
         ("Land acquisition and displacement disputes", "Early engagement and a transparent resettlement process")],
        ["Land availability", "Long-term funding commitments"],
        (0.10, 0.75, 0.10, 0.05),
    ),
    "forest_protection": _pb(
        "Protects existing forest from clearing and degradation, cutting forest loss and keeping stored carbon and habitat.",
        ["Map forest boundaries and current pressure points", "Establish baseline forest-loss monitoring", "Agree protection priorities"],
        ["Pilot patrolling and boundary demarcation in priority areas", "Start satellite-based alert monitoring"],
        ["Extend protection to all targeted areas", "Establish community co-management arrangements"],
        [FOREST, STATE, CITIZENS, RESEARCH],
        ["Boundary markers and patrol posts"],
        ["Satellite/remote-sensing alerts", "Field data collection tools"],
        ["Forest guards", "GIS analysts", "Community liaison staff"],
        ["Land-cover maps", "Forest-loss alerts"],
        ["Set protection and enforcement priorities"],
        ["Enforce forest-conservation rules as applicable"],
        ["Involve forest-edge communities in monitoring and protection"],
        [("Forest area under protection", None, "annual", "Forest department records"),
         ("Forest loss", "hectares/year", "annual", "Remote-sensing analysis")],
        [("Enforcement gaps allow continued clearing", "Combine patrols with remote-sensing alerts"),
         ("Local livelihood pressure drives encroachment", "Offer alternative livelihoods through community programmes")],
        ["Legal clarity on forest boundaries"],
        (0.35, 0.20, 0.35, 0.10),
    ),
    "reforestation": _pb(
        "Restores forest cover, increasing carbon sequestration, habitat and local water benefits as trees mature.",
        ["Identify degraded land suitable for restoration", "Select native species suited to each site", "Secure land access and nursery supply"],
        ["Plant a pilot area and test survival methods", "Set up nurseries and a survival-monitoring protocol"],
        ["Plant in phases with replanting for losses", "Begin long-term maintenance and protection"],
        [FOREST, STATE, CITIZENS, RESEARCH],
        ["Nurseries", "Fencing and access tracks"],
        ["Remote-sensing for cover monitoring", "Survival-survey tools"],
        ["Foresters", "Nursery workers", "Community planting groups"],
        ["Soil and land-suitability data", "Baseline forest cover"],
        ["Set species and site-selection guidance"],
        ["Land-use permissions as applicable"],
        ["Engage communities in planting and care"],
        [("Area restored", None, "annual", "Forest department records"),
         ("Seedling survival rate", "%", "annual", "Field surveys")],
        [("Low survival of planted seedlings", "Use native species, plan for replanting and early maintenance"),
         ("Planted areas later cleared or burned", "Pair planting with protection and fire prevention")],
        ["Land availability", "Nursery capacity"],
        (0.50, 0.10, 0.30, 0.10),
    ),
    "forest_fire_prevention": _pb(
        "Reduces the area lost to forest fires through early detection, fire-breaks and response readiness.",
        ["Map fire-prone areas", "Assess current detection and response capacity"],
        ["Install detection and create fire-breaks in priority areas", "Run response drills"],
        ["Extend coverage to all targeted areas", "Integrate alerts with response teams"],
        [FOREST, DISASTER, CITIZENS],
        ["Fire-breaks", "Watch posts and water points"],
        ["Fire-detection alerts", "Communication systems"],
        ["Fire-response crews", "GIS analysts"],
        ["Fire history", "Weather and fuel-load data"],
        ["Set fire-season readiness rules"],
        ["Fire-safety rules in forest areas as applicable"],
        ["Train and involve local fire volunteers"],
        [("Area covered by fire prevention", None, "annual", "Forest department records"),
         ("Area burned", "hectares/year", "annual", "Remote-sensing and field reports")],
        [("Detection or response delays", "Combine remote alerts with local volunteers and drills"),
         ("Extreme-weather years overwhelm preparedness", "Keep contingency resources for peak risk periods")],
        ["Reliable communications in forest areas"],
        (0.30, 0.30, 0.30, 0.10),
    ),
    "rainwater_harvesting": _pb(
        "Captures rainfall for storage or aquifer recharge, increasing local water availability and groundwater.",
        ["Survey buildings and sites suitable for harvesting", "Assess soil and aquifer recharge potential"],
        ["Install pilot structures", "Monitor captured volume and groundwater response"],
        ["Scale installation in phases", "Establish maintenance responsibilities"],
        [MUNICIPAL, WATER, CITIZENS, PRIVATE],
        ["Collection, storage and recharge structures"],
        ["Flow and groundwater-level measurement"],
        ["Hydrologists", "Installers", "Maintenance staff"],
        ["Rainfall records", "Groundwater levels"],
        ["Define installation guidance for buildings and public land"],
        ["Building and water-use rules as applicable"],
        ["Awareness and maintenance support for property owners"],
        [("Harvesting capacity installed", None, "quarterly", "Installation records"),
         ("Groundwater level index", "index", "quarterly", "Groundwater monitoring wells")],
        [("Structures fall into disuse without maintenance", "Assign maintenance responsibility and spot-check"),
         ("Poor-quality recharge water", "Add filtration at recharge points")],
        ["Suitable hydrogeology"],
        (0.35, 0.45, 0.12, 0.08),
    ),
    "wastewater_recycling": _pb(
        "Treats wastewater for reuse, reducing demand on freshwater sources.",
        ["Assess reuse demand by sector", "Assess existing treatment capacity and quality gaps"],
        ["Build or upgrade a pilot treatment unit", "Test reuse with a willing user group"],
        ["Expand treatment and distribution in phases", "Sign supply arrangements with reuse customers"],
        [WATER, MUNICIPAL, PCB, PRIVATE],
        ["Treatment plants and reuse pipelines"],
        ["Treatment technology", "Water-quality monitoring"],
        ["Process engineers", "Plant operators", "Laboratory staff"],
        ["Wastewater volumes and quality", "Reuse demand"],
        ["Define reuse quality and pricing approach"],
        ["Treated-water quality standards as applicable"],
        ["Communicate reuse safety and purposes to the public"],
        [("Recycling capacity installed", None, "quarterly", "Utility records"),
         ("Treated water reused", "million litres/year", "monthly", "Utility metering")],
        [("Public concerns about reuse", "Transparent testing and clear permitted uses"),
         ("Quality failures", "Continuous monitoring with defined shut-off rules")],
        ["Existing sewerage network"],
        (0.15, 0.65, 0.14, 0.06),
    ),
    "smart_irrigation": _pb(
        "Applies water to crops more precisely, cutting wasted water and easing pressure on supplies.",
        ["Identify farmland and crops suited to precision irrigation", "Assess water sources and farmer readiness"],
        ["Install on pilot farms", "Measure water use before and after"],
        ["Extend coverage in phases", "Provide farmer training and support"],
        [STATE, CITIZENS, PRIVATE, RESEARCH],
        ["Drip/sprinkler systems", "Sensors and controllers"],
        ["Soil-moisture sensing and scheduling tools"],
        ["Agricultural extension officers", "Installers"],
        ["Crop water-demand data", "Soil moisture data"],
        ["Design farmer support for adoption"],
        ["None specific identified; confirm local water-use rules"],
        ["Farmer training and field demonstrations"],
        [("Irrigated area covered", None, "seasonal", "Extension office records"),
         ("Water saved per hectare", "litres/ha", "seasonal", "Metered pilot farms")],
        [("Low farmer uptake or misuse", "Provide training and follow-up visits"),
         ("Equipment failure or theft", "Warranty, local service support")],
        ["Reliable water source", "Farmer participation"],
        (0.20, 0.55, 0.15, 0.10),
    ),
    "urban_tree_planting": _pb(
        "Adds street and park trees that shade surfaces and cool air, lowering local temperature and heat risk.",
        ["Map heat hotspots and planting space", "Select suitable species and plan maintenance"],
        ["Plant pilot streets or parks", "Track survival and canopy growth"],
        ["Plant in phases", "Establish a long-term care schedule"],
        [MUNICIPAL, CITIZENS, FOREST, RESEARCH],
        ["Planting sites and watering arrangements"],
        ["Canopy / land-surface temperature monitoring"],
        ["Horticulturists", "Maintenance crews"],
        ["Land-surface temperature", "Existing tree inventory"],
        ["Set tree-planting standards for public works and developments"],
        ["Tree-protection rules as applicable"],
        ["Invite residents to adopt and care for trees"],
        [("Trees planted", None, "quarterly", "Municipal records"),
         ("Local average temperature", "°C", "seasonal", "Weather stations / remote sensing")],
        [("Trees die for lack of care", "Fund maintenance and assign responsibility"),
         ("Conflicts with utilities or footpaths", "Coordinate siting with utilities in Phase 1")],
        ["Planting space and water supply"],
        (0.45, 0.15, 0.30, 0.10),
    ),
    "cool_roofs": _pb(
        "Applies reflective roof surfaces that reduce heat absorption, lowering indoor and local temperatures and cooling energy demand.",
        ["Identify priority buildings, such as heat-vulnerable housing", "Select materials and applicators"],
        ["Treat a pilot set of roofs", "Measure indoor and surface temperature changes"],
        ["Scale in phases", "Introduce guidance for new construction"],
        [MUNICIPAL, CITIZENS, PRIVATE, HEALTH],
        ["Roof surfaces"],
        ["Reflective coatings or membranes"],
        ["Trained applicators", "Programme staff"],
        ["Roof inventory", "Temperature measurements"],
        ["Set cool-roof guidance for buildings"],
        ["Building-code provisions as applicable"],
        ["Engage building owners and tenants"],
        [("Roof area treated", None, "quarterly", "Programme records"),
         ("Average local temperature", "°C", "seasonal", "Weather stations / remote sensing")],
        [("Coating degrades faster than assumed", "Specify durable materials; schedule re-inspection"),
         ("Low owner participation", "Prioritise public buildings and offer outreach")],
        ["Building owner consent"],
        (0.80, 0.0, 0.10, 0.10),
    ),
    "waste_segregation": _pb(
        "Households separate wet and dry waste at source. Collection crews keep the streams separate; wet waste goes to suitable composting or treatment, while dry recyclables are sorted for reuse or recycling. Tracking contamination and residual waste shows whether less is left unmanaged or sent to landfill.",
        ["Map household waste streams and current collection practices", "Check that sorting, composting and recycling capacity can receive each stream", "Design separate collection routes, bins and household instructions"],
        ["Explain wet and dry separation to participating households", "Collect each stream separately and keep it separate during transport", "Process wet waste and sort dry recyclables; record contamination and residual waste"],
        ["Expand collection only as processing capacity is confirmed", "Adjust routes and public guidance using pilot results", "Track material recovered and residual waste sent to landfill"],
        [WASTE, MUNICIPAL, CITIZENS, PRIVATE],
        ["Bins, collection vehicles, sorting/composting sites"],
        ["Route planning and tracking"],
        ["Collection crews", "Outreach workers"],
        ["Waste quantity and composition data"],
        ["Set source-segregation requirements"],
        ["Waste-handling rules as applicable"],
        ["Household awareness and feedback programme"],
        [("Households covered", None, "quarterly", "Municipal records"),
         ("Waste sent to landfill", "tonnes/year", "monthly", "Weighbridge records")],
        [("Households do not segregate correctly", "Outreach, feedback and clear collection rules"),
         ("Processing capacity limits value recovery", "Match rollout to sorting/composting capacity")],
        ["Processing and sorting capacity"],
        (0.30, 0.40, 0.20, 0.10),
    ),
    "recycling": _pb(
        "Increases recovery of materials from waste, reducing landfill volume and avoided emissions.",
        ["Assess available waste streams and markets for recovered materials", "Plan processing capacity"],
        ["Commission a pilot facility", "Test buyer arrangements for recovered material"],
        ["Add capacity in phases", "Formalise material supply and sales"],
        [WASTE, MUNICIPAL, PRIVATE, CITIZENS],
        ["Material recovery facilities"],
        ["Sorting and processing equipment"],
        ["Plant operators", "Quality-control staff"],
        ["Waste composition", "Recovered-material prices"],
        ["Define recovered-material handling and quality norms"],
        ["Facility permits as applicable"],
        ["Include informal waste workers in programme design"],
        [("Recycling capacity", None, "quarterly", "Facility records"),
         ("Waste diverted from landfill", "tonnes/year", "monthly", "Weighbridge records")],
        [("Weak markets for recovered materials", "Secure offtake arrangements early"),
         ("Contamination reduces yield", "Pair with source segregation")],
        ["Source-segregated feedstock"],
        (0.15, 0.65, 0.15, 0.05),
    ),
    "habitat_restoration": _pb(
        "Restores degraded ecosystems such as wetlands and woodlands, improving biodiversity and related ecosystem services.",
        ["Survey habitats and rank restoration sites", "Set ecological restoration targets"],
        ["Restore pilot sites", "Monitor species and ecosystem response"],
        ["Restore in phases", "Hand over to long-term management"],
        [FOREST, STATE, RESEARCH, CITIZENS],
        ["Restoration sites and access"],
        ["Biodiversity survey tools", "Remote sensing"],
        ["Ecologists", "Field crews"],
        ["Species surveys", "Habitat condition data"],
        ["Set restoration standards"],
        ["Protected-habitat rules as applicable"],
        ["Engage nearby communities and citizen scientists"],
        [("Habitat area restored", None, "annual", "Programme records"),
         ("Biodiversity index", "index", "annual", "Ecological surveys")],
        [("Slow ecological recovery", "Set realistic multi-year targets and adaptive management"),
         ("Invasive species or disturbance undo gains", "Include management and protection")],
        ["Land tenure clarity"],
        (0.50, 0.10, 0.30, 0.10),
    ),
    "protected_areas": _pb(
        "Places important land under formal protection, limiting damaging activity and conserving biodiversity.",
        ["Identify priority areas", "Consult landholders and communities"],
        ["Establish and demarcate pilot protected areas"],
        ["Extend protection and put management plans in place"],
        [FOREST, STATE, CITIZENS, RESEARCH],
        ["Boundary demarcation", "Management posts"],
        ["Mapping and monitoring tools"],
        ["Park/area managers", "Rangers"],
        ["Species and habitat maps", "Land tenure records"],
        ["Define management and access rules"],
        ["Legal designation processes as applicable"],
        ["Negotiate community use and benefit-sharing"],
        [("Area formally protected", None, "annual", "Forest department records"),
         ("Biodiversity index", "index", "annual", "Ecological surveys")],
        [("Local opposition or displacement concerns", "Early consultation and fair benefit arrangements"),
         ("Paper protection without enforcement", "Fund ranger capacity")],
        ["Legal designation"],
        (0.40, 0.15, 0.35, 0.10),
    ),
    "flood_management": _pb(
        "Builds drainage and flood-control infrastructure to lower flood risk.",
        ["Map flood-prone areas and drainage bottlenecks", "Prioritise works by risk reduction"],
        ["Build pilot drainage works", "Test performance in monsoon conditions"],
        ["Construct in phases", "Establish ongoing maintenance"],
        [MUNICIPAL, DISASTER, WATER, STATE, CITIZENS],
        ["Drains, culverts, retention areas"],
        ["Water-level sensors and flood modelling"],
        ["Civil and hydraulic engineers", "Maintenance crews"],
        ["Rainfall and flood history", "Drainage network maps"],
        ["Set drainage and floodplain-use guidance"],
        ["Floodplain and construction rules as applicable"],
        ["Share flood-risk information with residents"],
        [("Flood-control works built", None, "quarterly", "Project progress reports"),
         ("Flood risk index", "index", "annual", "Flood modelling and incident records")],
        [("Blocked or poorly maintained drains", "Fund and schedule maintenance"),
         ("Design events exceed assumptions", "Review design standards against updated rainfall records")],
        ["Land for works", "Upstream-downstream coordination"],
        (0.10, 0.75, 0.10, 0.05),
    ),
    "heat_action_plan": _pb(
        "Prepares the population for extreme heat through early warning, cooling spaces and outreach, lowering heat risk.",
        ["Identify vulnerable groups and areas", "Define warning thresholds and response roles"],
        ["Run the plan for one heat season in pilot areas", "Review response effectiveness"],
        ["Extend to the whole population covered", "Embed in annual preparedness"],
        [DISASTER, HEALTH, MUNICIPAL, CITIZENS],
        ["Cooling spaces and water points"],
        ["Heat early-warning and alert distribution"],
        ["Public-health staff", "Outreach workers"],
        ["Temperature forecasts", "Heat-related health records"],
        ["Adopt a heat-warning and response protocol"],
        ["Work-hour or outdoor-work guidance as applicable"],
        ["Outreach to vulnerable residents and workers"],
        [("Population covered by the plan", None, "annual", "Programme records"),
         ("Heat risk index", "index", "annual", "Health and weather data")],
        [("Warnings do not reach vulnerable people", "Use multiple channels and community networks"),
         ("Cooling spaces under-used", "Locate with community input and publicise")],
        ["Reliable forecasts and communications"],
        (0.35, 0.25, 0.30, 0.10),
    ),
}

GENERAL_RISKS = [
    ("Cost assumptions differ from real procurement prices",
     "Re-baseline unit costs with market quotes in Phase 1 and re-run the budget check"),
    ("Delivery slips beyond the time available",
     "Stage-gate each phase and keep a prioritised scope that can be trimmed"),
]


def _definition(intervention_id: str) -> Optional[Dict[str, Any]]:
    return INTERVENTION_REGISTRY.get(intervention_id)


def build_risks(intervention_ids: List[str]) -> List[Dict[str, Any]]:
    """
    Risks derived from the policy's own interventions (+ two general delivery
    risks). Probability and impact are deliberately None: no model supports
    a number, so none is invented.
    """
    risks: List[Dict[str, Any]] = []
    for iid in intervention_ids:
        playbook = PLAYBOOKS.get(iid)
        if not playbook:
            continue
        for risk, mitigation in playbook["risks"]:
            risks.append({
                "risk": risk, "mitigation": mitigation, "source": iid,
                "probability": None, "impact": None,
                "note": "Qualitative; no probability model is available.",
            })
    for risk, mitigation in GENERAL_RISKS:
        risks.append({
            "risk": risk, "mitigation": mitigation, "source": "policy",
            "probability": None, "impact": None,
            "note": "Qualitative; no probability model is available.",
        })
    return risks


def _collect(playbooks: Dict[str, Dict[str, Any]], key: str) -> List[Dict[str, str]]:
    out, seen = [], set()
    for iid, pb in playbooks.items():
        for text in pb[key]:
            if text not in seen:
                seen.add(text)
                out.append({"text": text, "source": iid})
    return out


# How the available time is split between (plan, trial, roll-out, keep-running)
# depends on the kind of action: quick-to-deploy programmes, heavy construction,
# nature-based work that matures slowly, and ongoing operating plans.
PACE_PROFILES = {
    "quick": (0.10, 0.20, 0.40, 0.30),
    "build": (0.20, 0.15, 0.45, 0.20),
    "grow": (0.10, 0.15, 0.35, 0.40),
    "ongoing": (0.10, 0.15, 0.25, 0.50),
}
PACE_OF = {
    "metro_expansion": "build", "flood_management": "build", "wastewater_recycling": "build",
    "recycling": "build", "waste_segregation": "ongoing",
    "reforestation": "grow", "urban_tree_planting": "grow", "habitat_restoration": "grow",
    "forest_protection": "grow", "protected_areas": "grow",
    "heat_action_plan": "ongoing", "forest_fire_prevention": "ongoing",
}
PACE_NOTES = {
    "quick": None,
    "build": "Large construction work takes longer to plan, so more time is set aside at the start.",
    "grow": "Trees and habitats take years to mature, so a long period is kept for care and monitoring.",
    "ongoing": "This kind of plan keeps running every year, so most of the time is spent operating and improving it.",
}


def _blend_shares(ids: List[str], allocations: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Cost-weighted blend of the pace of each action in the policy (equal weights without costs)."""
    if not ids:
        return {"shares": (0.10, 0.25, 0.40, 0.25), "dominant": "quick"}
    weights = {i: max(allocations.get(i, {}).get("cost_crore") or 0.0, 0.0) for i in ids}
    if not any(weights.values()):
        weights = {i: 1.0 for i in ids}
    total = sum(weights.values())
    blended = [0.0, 0.0, 0.0, 0.0]
    by_kind: Dict[str, float] = {}
    for i in ids:
        kind = PACE_OF.get(i, "quick")
        by_kind[kind] = by_kind.get(kind, 0.0) + weights[i]
        for n, share in enumerate(PACE_PROFILES[kind]):
            blended[n] += share * weights[i] / total
    return {"shares": tuple(blended), "dominant": max(by_kind, key=by_kind.get)}


def _phase_windows(start_year: int, years_available: Optional[int], shares=PHASE_SHARES) -> List[Dict[str, Any]]:
    """Contiguous windows from cumulative shares. With a very short horizon, adjacent phases may share a year."""
    horizon = years_available if years_available and years_available > 0 else DEFAULT_HORIZON_YEARS
    bounds, cumulative = [start_year], 0.0
    for share in shares:
        cumulative += share
        bounds.append(start_year + int(round(cumulative * horizon)))
    windows = []
    for i in range(len(shares)):
        first = bounds[i]
        last = max(first, bounds[i + 1] - 1)
        windows.append({"start_year": first, "end_year": last})
    windows[-1]["end_year"] = max(windows[-1]["end_year"], start_year + horizon)
    return windows


def _effect_rows(intervention_id: str, quantity: float) -> List[Dict[str, Any]]:
    rows = []
    for impact in INTERVENTION_REGISTRY[intervention_id]["impacts"]:
        indicator = INDICATOR_REGISTRY.get(impact["indicator"])
        if not indicator:
            continue
        sign = 1.0 if impact["effect_type"] == "increases" else -1.0
        rows.append({
            "indicator": impact["indicator"],
            "indicator_name": indicator["name"],
            "modelled_change": sign * impact["coefficient"] * quantity,
            "unit": indicator["unit"],
            "is_primary": impact["is_primary"],
            "basis": "Model-assumption coefficient x modelled quantity (linear, single-step)",
        })
    return rows


def _target_kpi(policy: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The KPI for the policy's own target indicator — computed, not invented."""
    status = policy.get("target_status") or {}
    impact = policy.get("primary_impact")
    requirement = policy.get("structured_requirement") or {}
    goal = requirement.get("goal") or {}
    indicator_id = (impact or status or {}).get("indicator")
    if not indicator_id or indicator_id not in INDICATOR_REGISTRY:
        return None
    indicator = INDICATOR_REGISTRY[indicator_id]
    baseline_entry = BASELINE.get(indicator_id) or {}
    baseline = impact.get("baseline") if impact else baseline_entry.get("value")
    projected = impact.get("projected") if impact else None
    target_value = policy.get("target")
    if target_value is None:
        target_value = goal.get("target_value")
    target_unit = policy.get("target_unit") or goal.get("target_unit") or "percent"
    target_direction = normalize_target_direction(
        policy.get("target_direction") or goal.get("target_direction"),
        target_unit,
        indicator_id,
        goal.get("action"),
    )
    target = None
    basis = "No numeric target was set."
    if target_value is not None and baseline is not None:
        if target_unit == "percent":
            reduction = target_direction == "decrease"
            factor = 1 - target_value / 100 if reduction else 1 + target_value / 100
            target = round(baseline * factor, 4)
            basis = (
                f"{target_value:g}% {'reduction' if reduction else 'increase'} "
                "from the model baseline"
            )
        elif status.get("target_status") != "target_unit_incompatible":
            target = target_value
            basis = f"Absolute level target ({target_direction})"
        else:
            basis = "The supplied target uses incompatible units and cannot be compared."
    elif target_value is not None:
        basis = "A baseline is required before this target can be calculated."
    return {
        "name": indicator["name"],
        "indicator": indicator_id,
        "baseline": baseline,
        "target": target,
        "projected": projected,
        "baseline_basis": (
            "No measured starting value is available."
            if baseline is None
            else "User-provided starting value."
            if goal.get("baseline_source") == "user_provided"
            else "ClimateVerse model baseline; confirm with local measurements."
            if baseline_entry.get("source_type") == "model_assumption"
            else "Baseline from the selected policy model."
        ),
        "projection_basis": (
            "Simplified ClimateVerse model estimate; not a verified forecast."
            if projected is not None else "No modelled projection is available."
        ),
        "measurement_unit": indicator["unit"],
        "measurement_frequency": "annual",
        "data_source": "City-level monitoring data for this indicator (to be established in Phase 1)",
        "basis": basis,
        "source": "policy",
        "is_primary": True,
    }


def build_kpis(policy: Dict[str, Any]) -> List[Dict[str, Any]]:
    kpis: List[Dict[str, Any]] = []
    target_kpi = _target_kpi(policy)
    if target_kpi:
        kpis.append(target_kpi)
    known_indicators = {item["indicator"] for item in kpis}
    for impact in policy.get("co_benefits", []):
        indicator_id = impact.get("indicator")
        indicator = INDICATOR_REGISTRY.get(indicator_id)
        if not indicator or indicator_id in known_indicators or impact.get("projected") is None:
            continue
        kpis.append({
            "name": f"Modelled change in {indicator['name']}",
            "indicator": indicator_id,
            "baseline": impact.get("baseline"),
            "target": None,
            "projected": impact.get("projected"),
            "baseline_basis": "Starting value is not available; collect local measurements.",
            "projection_basis": "Simplified ClimateVerse model estimate; not a verified forecast.",
            "measurement_unit": indicator["unit"],
            "measurement_frequency": "annual",
            "data_source": f"Local monitoring data for {indicator['name']} (to be established)",
            "basis": "ClimateVerse model projection; verify with local measurements before using as a delivery target.",
            "source": "policy",
            "is_primary": False,
        })
        known_indicators.add(indicator_id)
    quantities = {a["intervention_id"]: a for a in policy.get("allocations", [])}
    for iid in policy.get("interventions", []):
        pb, definition = PLAYBOOKS.get(iid), _definition(iid)
        if not pb or not definition:
            continue
        for index, (name, unit, frequency, source) in enumerate(pb["kpis"]):
            is_deployment = index == 0
            measurement_unit = unit or definition["implementation_unit"]
            kpis.append({
                "name": name,
                "indicator": None,
                "baseline": None,
                "target": quantities[iid]["quantity"] if (is_deployment and iid in quantities) else None,
                "projected": None,
                "baseline_basis": "No measured starting value is recorded. Measure it before rollout.",
                "projection_basis": "Confirm progress from programme records.",
                "measurement_unit": _plain_implementation_unit(measurement_unit),
                "measurement_frequency": frequency,
                "data_source": source,
                "basis": (
                    "Target = quantity the budget model allocates to this intervention"
                    if is_deployment else "Baseline and target to be set after the Phase 1 assessment"
                ),
                "source": iid,
                "is_primary": False,
            })
    if "recycling" in policy.get("interventions", []):
        kpis.append({
            "name": "Operating cost per tonne recycled",
            "indicator": None,
            "baseline": None,
            "target": None,
            "projected": None,
            "baseline_basis": "Set during the pilot.",
            "projection_basis": "Confirm progress from operating records.",
            "measurement_unit": "₹/tonne",
            "measurement_frequency": "monthly",
            "data_source": "Facility operating records and weighbridge records",
            "basis": "Measure during the pilot; ClimateVerse does not estimate operating costs.",
            "source": "policy",
            "is_primary": False,
        })
    return kpis


def build_implementation_plan(policy: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deterministic plan for ONE policy dict (a policy_engine_v2 candidate, or a
    persisted snapshot). Works without Ollama or a network connection.
    """
    ids = [i for i in policy.get("interventions", []) if i in PLAYBOOKS]
    playbooks = {iid: PLAYBOOKS[iid] for iid in ids}
    allocations = {a["intervention_id"]: a for a in policy.get("allocations", [])}
    timeline = policy.get("timeline") or {}
    start_year = timeline.get("start_year") or date.today().year
    years_available = timeline.get("years_available")
    blend = _blend_shares(ids, allocations)
    original_shares = blend["shares"]
    phase_shares = (
        original_shares[0] * 0.6,
        original_shares[0] * 0.4,
        original_shares[1],
        original_shares[2],
        original_shares[3],
    )
    estimate_years = max(
        (PLAN_DURATION_YEARS.get(PACE_OF.get(iid, "quick"), 2) for iid in ids),
        default=2,
    )
    # Large rollouts and linked waste streams need more time for sequencing;
    # the local capacity needed to make this precise is not available here.
    if "waste_segregation" in ids and "recycling" in ids:
        estimate_years += 1
    if any(
        allocations.get(iid, {}).get("quantity", 0) >= INTERVENTION_REGISTRY[iid]["max_quantity"] * 0.75
        for iid in ids if iid in INTERVENTION_REGISTRY
    ):
        estimate_years += 1
    plan_years = estimate_years
    windows = _phase_windows(start_year, plan_years, phase_shares)
    deadline_year = timeline.get("deadline_year")
    estimated_end_year = windows[-1]["end_year"]
    timing_basis = "Proposed schedule, not verified. Phase order is indicative; confirm timing after checking local capacity, funding and approvals."
    if deadline_year:
        timing_basis += f" User deadline: {deadline_year}; feasibility has not been verified."

    # ---- phases ----
    phase_milestones = (
        "Review baseline data, proposed sites and capacity assumptions with local stakeholders.",
        "Check site availability, local requirements and procurement needs before committing funds.",
        "Record pilot performance and resolve operational issues before expanding.",
        "Expand only after pilot lessons, supply and operating capacity have been reviewed.",
        "Assign owners for each measure and use regular reviews to adjust delivery.",
    )
    phase_local_checks = (
        "Confirm baseline data, candidate areas and key assumptions with local teams.",
        "Verify site suitability, relevant approvals, utilities and procurement requirements locally.",
        "Agree the pilot area, readiness checks and feedback process before launch.",
        "Confirm rollout sequence, operating capacity and stakeholder handoffs before expansion.",
        "Agree measure owners, data sources and review frequency; set numeric targets after the local baseline.",
    )
    phases = []
    for index, name in enumerate(PHASE_NAMES):
        window = windows[index]
        activities, deliverables, agencies = [], [], []
        if index in (0, 2, 3):
            key = {0: "plan", 2: "pilot", 3: "scale"}[index]
            for iid, pb in playbooks.items():
                definition = INTERVENTION_REGISTRY[iid]
                for text in pb["activities"][key]:
                    activities.append({"text": text, "source": iid})
                deliverable_text = {
                    0: f"Baseline, site and capacity assessment for {definition['name']}",
                    2: f"Pilot results and lessons for {definition['name']}",
                    3: f"{definition['name']} rollout plan matched to the modelled quantity "
                       f"({allocations[iid]['quantity']:,} {definition['implementation_unit']})"
                       if iid in allocations else f"{definition['name']} rollout plan",
                }[index]
                deliverables.append({"text": deliverable_text, "source": iid})
                agencies += [s for s in pb["stakeholders"] if s not in agencies]
        elif index == 1:
            for iid, pb in playbooks.items():
                definition = INTERVENTION_REGISTRY[iid]
                setup_items = (
                    pb["infrastructure"] + pb["technology"] + pb["human_resources"]
                )
                activities.extend(
                    {"text": f"Confirm {item.lower()} requirements for {definition['name']} against the modelled capacity", "source": iid}
                    for item in setup_items
                )
                activities.append({
                    "text": f"Verify proposed sites, local operating requirements and procurement needs for {definition['name']} before committing funds",
                    "source": iid,
                })
                deliverables.append({
                    "text": f"Locally reviewed infrastructure, equipment and staffing plan for {definition['name']}",
                    "source": iid,
                })
                agencies += [s for s in pb["stakeholders"] if s not in agencies]
        else:
            for iid, pb in playbooks.items():
                activities.append({"text": f"Track {pb['kpis'][0][0].lower()} and operate/maintain {INTERVENTION_REGISTRY[iid]['name'].lower()}", "source": iid})
            activities.append({"text": "Review KPIs against targets and adjust the programme", "source": "policy"})
            deliverables = [
                {"text": "Progress report using measured values and available model estimates", "source": "policy"},
                {"text": "Evaluation of results versus the modelled projection", "source": "policy"},
            ]
            agencies = [MUNICIPAL, STATE, RESEARCH]
        phases.append({
            "phase": index + 1,
            "name": name,
            "start_year": window["start_year"],
            "end_year": window["end_year"],
            "duration": "Indicative phase; timing to confirm locally",
            "timing_basis": timing_basis,
            "activities": activities,
            "deliverables": deliverables,
            "milestones": [phase_milestones[index]],
            "local_verification": [phase_local_checks[index]],
            "responsible_agencies": agencies,
        })

    # ---- how it works ----
    how_it_works = []
    for iid in ids:
        definition = INTERVENTION_REGISTRY[iid]
        alloc = allocations.get(iid, {})
        quantity = alloc.get("quantity", 0)
        how_it_works.append({
            "intervention_id": iid,
            "name": definition["name"],
            "mechanism": PLAYBOOKS[iid]["mechanism"],
            "quantity": quantity,
            "unit": definition["implementation_unit"],
            "cost_crore": alloc.get("cost_crore"),
            "expected_impact": _effect_rows(iid, quantity),
        })
    combined_waste_note = (
        "Household separation keeps wet and dry streams apart; the recycling facility can then sort cleaner dry material and prepare it for buyers."
        if "waste_segregation" in ids and "recycling" in ids else None
    )

    # ---- funding ----
    total = policy.get("total_cost_crore") or 0.0
    by_intervention = [
        {
            "intervention_id": iid,
            "name": INTERVENTION_REGISTRY[iid]["name"],
            "quantity": allocations[iid]["quantity"],
            "unit": INTERVENTION_REGISTRY[iid]["implementation_unit"],
            "cost_crore": allocations[iid]["cost_crore"],
            "share_pct": (allocations[iid]["cost_crore"] / total * 100) if total else 0.0,
        }
        for iid in ids if iid in allocations
    ]
    category_source_shares = {
        "infrastructure": {"infrastructure": 1.0},
        "equipment": {"implementation": 0.4},
        "staffing": {"implementation": 0.6},
        "operations": {"operations": 1.0},
        "monitoring": {"monitoring": 1.0},
    }
    by_category = []
    for category, source_shares in category_source_shares.items():
        amount = math.fsum(
            allocations[iid]["cost_crore"] * math.fsum(
                playbooks[iid]["cost_split"][source] * share
                for source, share in source_shares.items()
            )
            for iid in ids if iid in allocations
        )
        by_category.append({
            "category": category,
            "cost_crore": amount,
            "share_pct": (amount / total * 100) if total else 0.0,
        })
    funding_breakdown = {
        "total_cost_crore": total,
        "budget_crore": policy.get("budget"),
        "by_intervention": by_intervention,
        "by_category": by_category,
        "basis": (
            "The total is a ClimateVerse cost-model estimate, not a verified quote. Category "
            "amounts are illustrative allocations derived from intervention-type ratios; "
            "staffing and equipment split the model's implementation allowance."
        ),
    }

    kpis = build_kpis(policy)
    monitoring_plan = [
        {
            "what_to_measure": k["name"],
            "frequency": k["measurement_frequency"],
            "data_source": k["data_source"],
            "potential_monitor": MUNICIPAL if k["source"] == "policy" else (
                PLAYBOOKS[k["source"]]["stakeholders"][0] if k["source"] in PLAYBOOKS else MUNICIPAL),
            "success_criterion": (
                f"Reaches {k['target']:g} {k['measurement_unit']}" if isinstance(k.get("target"), (int, float))
                else "Target to be set after Phase 1 baseline"
            ),
            "source": k["source"],
        }
        for k in kpis
    ]

    risks = build_risks(ids)
    all_agencies = []
    for pb in playbooks.values():
        for role in pb["stakeholders"]:
            if role not in all_agencies:
                all_agencies.append(role)

    resources = []
    for category, key in (("Human resources", "human_resources"), ("Infrastructure", "infrastructure"),
                          ("Technology", "technology"), ("Data", "data")):
        for item in _collect(playbooks, key):
            resources.append({"category": category, **item})
    resources.append({"category": "Funding", "text": f"Estimated ₹{total:,.2f} crore (cost-model estimate)", "source": "policy"})

    objective = policy.get("objective") or "No specific target provided. This plan explores what can be achieved within your budget."
    names = [INTERVENTION_REGISTRY[i]["name"] for i in ids]
    requirement = policy.get("structured_requirement") or {}
    goal = requirement.get("goal") or {}
    strategy_summary = (
        f"This plan combines {', '.join(names)}: "
        + "; ".join(PLAYBOOKS[iid]["mechanism"].rstrip(".") for iid in ids)
        + ". Start with local checks and a pilot, then expand based on results."
        if ids else "No supported actions are available for this policy yet."
    )
    primary = policy.get("primary_impact") or {}
    indicator = INDICATOR_REGISTRY.get(primary.get("indicator") or "")
    target_kpi = _target_kpi(policy)
    target_value = target_kpi.get("target") if target_kpi else goal.get("target_value", policy.get("target"))
    if target_value is None:
        expected_outcome = "No specific target provided. This plan explores what can be achieved within your budget."
    elif primary.get("projected") is None:
        expected_outcome = "A model-projected outcome is not available for this target."
    else:
        unit = (target_kpi or {}).get("measurement_unit") or (indicator["unit"] if indicator else (goal.get("target_unit_label") or ""))
        baseline = primary.get("baseline")
        projected = primary["projected"]
        baseline_text = f"from {baseline:g} to " if baseline is not None else "to "
        target_text = f"; user target: {target_value:g} {unit}" if unit else f"; user target: {target_value:g}"
        if policy.get("goal_direction_aligned") is False:
            expected_outcome = f"Model estimate: {baseline_text}{projected:g} {unit}, moving opposite to the requested direction; the target is not met" + target_text + "."
        else:
            change = projected - baseline if baseline is not None else None
            movement = "increase" if change is not None and change > 0 else "decrease" if change is not None and change < 0 else "change"
            expected_outcome = f"Model estimate: {movement} to {projected:g} {unit}" + target_text + "."
    overview = (
            f"{policy.get('name', 'This policy')} combines {', '.join(names)} to pursue: {objective} "
        f"The plan below is derived from these interventions and the quantities the cost model allocates to them."
        if ids else "No supported interventions are present in this policy, so no implementation plan could be derived."
    )

    return {
        "overview": overview,
        "timeline_assessment": timing_basis,
        "estimated_duration_years": plan_years,
        "implementation_context": {
            "city_or_region": requirement.get("location") or policy.get("location"),
            "goal": objective,
            "target_value": goal.get("target_value", policy.get("target")),
            "target_unit": goal.get("target_unit", policy.get("target_unit")),
            "target_unit_label": goal.get("target_unit_label"),
            "target_direction": goal.get("target_direction", policy.get("target_direction")),
            "budget_crore": (requirement.get("budget") or {}).get("value", policy.get("budget")),
            "deadline": requirement.get("deadline") or timeline.get("deadline_year"),
        },
        "executive_summary": {
            "what_it_does": overview,
            "strategy_summary": strategy_summary,
            "policy_objective": objective,
            "how_it_works": " ".join(
                PLAYBOOKS[iid]["mechanism"] for iid in ids
            ) + (" " + combined_waste_note if combined_waste_note else "")
            or "No supported intervention process is available for this policy.",
            "expected_outcome": expected_outcome,
            "why_it_addresses_the_problem": (
                f"Each intervention is modelled to move {INDICATOR_REGISTRY[(policy.get('primary_impact') or {}).get('indicator')]['name']} "
                "and related indicators (see 'How it works')."
                if (policy.get("primary_impact") or {}).get("indicator") in INDICATOR_REGISTRY
                else "The selected interventions have no modelled effect on the stated target indicator; see 'How it works' for what they do affect."
            ),
            "interventions": names,
        },
        "how_it_works": how_it_works,
        "implementation_phases": phases,
        "responsible_agencies": [{"role": r, "note": "Potential responsible stakeholder"} for r in all_agencies],
        "stakeholder_note": STAKEHOLDER_NOTE,
        "required_resources": resources,
        "infrastructure_requirements": _collect(playbooks, "infrastructure"),
        "technology_requirements": _collect(playbooks, "technology"),
        "funding_breakdown": funding_breakdown,
        "policy_actions": _collect(playbooks, "policy_actions"),
        "regulatory_actions": _collect(playbooks, "regulatory_actions"),
        "public_participation": _collect(playbooks, "public_participation"),
        "kpis": kpis,
        "monitoring_plan": monitoring_plan,
        "evaluation_approach": (
            "Compare measured values with the user target and model estimate where both are available; record the difference."
            if target_value is not None else
            "Track measured values over time and compare them with model estimates where available. No target-achievement score is used."
        ),
        "risks": risks,
        "mitigation": [{"risk": r["risk"], "mitigation": r["mitigation"], "source": r["source"]} for r in risks],
        "dependencies": _collect(playbooks, "dependencies"),
        "assumptions": list(policy.get("assumptions") or []),
        "limitations": [
            "Impacts and costs come from simplified model assumptions, not validated forecasts.",
            "Phase windows are an illustrative split of available time, not a schedule.",
            "Stakeholders are generic roles; no specific scheme, subsidy or regulation is asserted.",
        ],
        "generated_for": {"policy_id": policy.get("policy_id"), "interventions": ids},
        "generated_by": {
            "method": "deterministic_registry_playbooks",
            "local_model_narrative": False,
            "plan_version": PLAN_VERSION,
        },
    }


# ============================================================
# PLAIN-LANGUAGE (CITIZEN) SUMMARY — presentation only
# ============================================================
#
# Everything numeric below is READ from the policy (cost, timeline, impact,
# target); the wording per intervention is a short, generic description of
# what that kind of action is. Nothing here feeds back into generation,
# scoring or storage, and no internal parameter names are exposed.

PLAIN: Dict[str, Dict[str, Any]] = {
    "solar_expansion": dict(theme="Solar power", what="Installing solar panels on rooftops and open land so more of the city's electricity comes from the sun.",
        does=["Produces clean electricity that replaces power from coal and gas", "Reduces the pollution that comes from burning fuel"],
        steps=["Find suitable rooftops and land, and check the local power network can take the extra electricity", "Install a first set of panels and check they perform as expected", "Install the remaining panels in stages and publish how much power they produce"],
        who=["Households and businesses buying electricity", "Neighbourhoods near power plants, through cleaner air"],
        watch=["The local power network may need upgrades before new panels can connect", "Real prices may differ from the estimate, so costs should be re-checked early"]),
    "wind_energy": dict(theme="Wind power", what="Building wind turbines at suitable sites to generate clean electricity.",
        does=["Produces clean electricity that replaces fossil-fuel power", "Cuts the emissions linked to electricity use"],
        steps=["Measure wind at possible sites and check land, wildlife and access to the power lines", "Set up a small first project and compare its output with expectations", "Build the rest in stages and report the electricity produced"],
        who=["Everyone who uses grid electricity", "Landowners who host turbines"],
        watch=["Good sites are limited, and local communities should be consulted early", "Output depends on how windy the chosen sites really are"]),
    "battery_storage": dict(theme="Battery storage", what="Large batteries that store spare clean electricity and release it when demand is high.",
        does=["Lets more solar and wind power actually be used", "Eases pressure on the grid at busy times"],
        steps=["Choose locations where storage helps most and check safety needs", "Install and test one battery site", "Add more storage in stages and connect it to the grid operator's plans"],
        who=["Electricity users, through a steadier supply", "Operators of solar and wind projects"],
        watch=["Batteries need proper fire-safety measures and good siting", "Clear rules are needed on how stored power is used and paid for"]),
    "ev_adoption": dict(theme="Electric vehicles", what="Helping people and fleets switch from petrol and diesel vehicles to electric ones, with enough charging points.",
        does=["Cuts exhaust pollution on the road", "Reduces carbon emissions as electricity gets cleaner"],
        steps=["Study which vehicles to switch first and where charging is needed", "Start a small incentive scheme, switch a pilot fleet and open the first charging points", "Expand incentives and charging in stages and track how many vehicles switch"],
        who=["Drivers and fleet owners", "People living along busy roads, through cleaner air"],
        watch=["Charging points need to be ready before many people switch", "More electric vehicles mean more electricity demand in some areas"]),
    "public_transport": dict(theme="Better public transport", what="Adding buses and improving routes and frequency so more people choose public transport over private vehicles.",
        does=["Takes cars and two-wheelers off the road", "Gives people a cheaper, more regular way to travel"],
        steps=["Study where people travel and plan better routes and bus lanes", "Start new buses on a few busy routes and count passengers", "Add buses and bus lanes in stages and adjust routes using passenger numbers"],
        who=["Daily commuters, students and workers", "Residents of busy corridors, through less traffic and fumes"],
        watch=["Road space is needed for bus lanes, which requires agreement with traffic authorities", "Passenger numbers may grow more slowly than hoped, so routes should be reviewed regularly"]),
    "metro_expansion": dict(theme="Metro rail", what="Building new metro rail lines so many trips move from roads to rail.",
        does=["Moves large numbers of people without road traffic", "Reduces transport emissions over the long term"],
        steps=["Prepare route options, passenger forecasts and impact studies", "Finish detailed designs and approvals, then begin the first construction work", "Build in sections and open each one after safety checks"],
        who=["Daily commuters across the city", "Businesses along the route"],
        watch=["Metro projects take long and costs can grow", "Land acquisition and the effect on nearby residents need careful, early handling"]),
    "forest_protection": dict(theme="Protecting forests", what="Stopping existing forest from being cleared or damaged.",
        does=["Keeps the carbon already stored in trees", "Protects wildlife and water sources"],
        steps=["Map forest boundaries and where the pressure is highest", "Start patrols, boundary marking and satellite alerts in priority areas", "Extend protection everywhere it is needed and involve nearby communities"],
        who=["Forest-edge communities and wildlife", "Everyone downstream, through cleaner air and water"],
        watch=["Rules only work if they are enforced", "Local people need alternative livelihoods so they are not pushed to clear forest"]),
    "reforestation": dict(theme="Planting forests", what="Restoring forest on degraded land by planting suitable native trees.",
        does=["Absorbs carbon dioxide as the trees grow", "Brings back habitat and improves local water"],
        steps=["Pick degraded land and the right native species, and secure nurseries", "Plant a trial area and learn what helps trees survive", "Plant in stages, replace trees that die and look after the sites"],
        who=["Local communities, through jobs and healthier land", "Wildlife and future generations"],
        watch=["Trees take years to grow, so benefits come slowly", "Planted areas need protection and care to survive"]),
    "forest_fire_prevention": dict(theme="Preventing forest fires", what="Detecting fires early and preparing so less forest is lost to fire.",
        does=["Reduces the area of forest burned each year", "Protects nearby homes and air quality"],
        steps=["Map the areas most at risk and review current response capacity", "Set up fire-breaks and early warning in the riskiest areas, and run drills", "Extend coverage and link alerts to response teams"],
        who=["Villages and towns near forests", "Wildlife and forest workers"],
        watch=["Unusually dry years can still overwhelm preparations", "Alerts need reliable communication in remote areas"]),
    "rainwater_harvesting": dict(theme="Rainwater harvesting", what="Collecting rainwater and guiding it into storage or the ground, so more water is available.",
        does=["Increases the water available in dry months", "Raises groundwater levels over time"],
        steps=["Survey buildings and sites where rainwater can be collected", "Install a first set of structures and watch the results", "Install more in stages and agree who maintains them"],
        who=["Households and neighbourhoods short of water", "Farmers relying on groundwater"],
        watch=["Systems stop working if nobody maintains them", "Collected water may need filtering before it is used"]),
    "wastewater_recycling": dict(theme="Recycling wastewater", what="Treating used water so it can be reused instead of drawing more fresh water.",
        does=["Reduces demand on fresh water sources", "Provides a steady supply for industry, gardens and cooling"],
        steps=["Find who could use treated water and check current treatment capacity", "Build or upgrade one treatment unit and test reuse", "Expand treatment and supply in stages"],
        who=["Industries and public spaces that use large amounts of water", "Residents, through steadier water supply"],
        watch=["People need clear information that reused water is safe for its permitted uses", "Water quality must be tested continuously"]),
    "smart_irrigation": dict(theme="Efficient irrigation", what="Helping farmers water crops precisely, using drip systems and sensors, so less water is wasted.",
        does=["Saves water on farms", "Can lower farmers' pumping and water costs"],
        steps=["Identify farms and crops that suit the systems and check water sources", "Install on a few pilot farms and measure the water saved", "Extend in stages with farmer training and support"],
        who=["Farmers", "Communities sharing the same water sources"],
        watch=["Farmers need training and follow-up support to use the systems well", "Equipment needs servicing and protection from theft or damage"]),
    "urban_tree_planting": dict(theme="Urban tree planting", what="Planting trees along streets and in parks to give shade and cool the city.",
        does=["Lowers temperatures in hot neighbourhoods", "Improves air quality and makes streets more pleasant"],
        steps=["Map the hottest areas and available planting space, and choose suitable species", "Plant a few streets or parks first and check how many trees survive", "Plant in stages and set a long-term watering and care plan"],
        who=["Residents of hot, crowded neighbourhoods", "Pedestrians, children and older people"],
        watch=["Young trees need regular watering and care", "Planting must be coordinated with utilities and footpaths"]),
    "cool_roofs": dict(theme="Cool roofs", what="Coating roofs with reflective material so buildings absorb less heat.",
        does=["Keeps homes cooler in summer", "Lowers the need for fans and air-conditioning"],
        steps=["Choose priority buildings, such as heat-affected housing, and pick materials", "Treat a first set of roofs and check the temperature difference", "Treat more roofs in stages and encourage it in new buildings"],
        who=["Residents of top-floor and low-income homes", "Everyone, through a slightly cooler city"],
        watch=["Coatings wear out and may need re-applying", "Building owners need to agree and take part"]),
    "waste_segregation": dict(theme="Waste separation", what="Separating wet, dry and recyclable waste at home so more can be reused or composted.",
        does=["Sends less waste to landfill", "Makes recycling and composting possible"],
        steps=["Map households and design collection routes and bins", "Run it in a few wards and see how well people separate waste", "Extend to more areas and adjust collection and processing"],
        who=["Residents, through cleaner streets", "Waste collectors and recyclers"],
        watch=["It only works if households separate waste correctly, which needs ongoing awareness", "Sorting and composting capacity must keep up with collection"]),
    "recycling": dict(theme="Recycling", what="Building facilities that recover useful materials from waste.",
        does=["Reduces the amount of waste in landfills", "Recovers materials that can be sold and reused"],
        steps=["Check what waste is available and who would buy recovered materials", "Open a trial facility and test selling the materials", "Add capacity in stages and set up regular supply and sales"],
        who=["Residents living near landfills", "Waste workers and recycling businesses"],
        watch=["Recovered materials need reliable buyers", "Mixed or dirty waste reduces how much can be recovered"]),
    "habitat_restoration": dict(theme="Restoring nature", what="Bringing back damaged natural areas such as wetlands and woodland.",
        does=["Helps wildlife and plants recover", "Improves water, soil and local climate"],
        steps=["Survey damaged areas and decide which to restore first", "Restore a few sites and watch how nature responds", "Restore more sites in stages and hand over to long-term care"],
        who=["Wildlife and nearby communities", "People who use these areas for recreation"],
        watch=["Nature recovers slowly, so progress takes years", "Invasive species or disturbance can undo the work"]),
    "protected_areas": dict(theme="Protected areas", what="Giving important natural land formal protection so damaging activity is limited.",
        does=["Safeguards wildlife and natural habitat", "Keeps natural land from being built over or cleared"],
        steps=["Choose priority areas and speak with landholders and communities", "Mark out and protect a few areas first", "Protect more areas and put management plans in place"],
        who=["Wildlife", "Future generations and nearby communities"],
        watch=["People who use the land need to be consulted and treated fairly", "Protection needs staff to enforce it"]),
    "flood_management": dict(theme="Flood protection", what="Improving drains and flood-control works so water flows away instead of flooding streets.",
        does=["Reduces flooding during heavy rain", "Protects homes, roads and businesses"],
        steps=["Map flood-prone areas and blocked drains, and rank the worst spots", "Build a few works first and see how they cope in the monsoon", "Build the rest in stages and set up regular maintenance"],
        who=["Residents of low-lying areas", "Shops, businesses and commuters affected by waterlogging"],
        watch=["Drains must be cleaned and maintained, or they stop working", "Works may need land and coordination across neighbouring areas"]),
    "heat_action_plan": dict(theme="Heat protection plan", what="Warning people before extreme heat and providing cooling spaces and advice, especially for those most at risk.",
        does=["Reduces illness and deaths from extreme heat", "Helps outdoor workers and older people stay safe"],
        steps=["Identify who is most at risk and agree who does what during a heatwave", "Run the plan for one hot season in a few areas and review it", "Extend it across the city and repeat it every year"],
        who=["Older people, children and outdoor workers", "Residents of crowded, low-income areas"],
        watch=["Warnings must actually reach vulnerable people", "Cooling spaces need to be located with community input and publicised"]),
}

PLAIN_PHASES = (
    "Prepare and assess",
    "Set up infrastructure",
    "Run a pilot",
    "Expand in stages",
    "Monitor and improve",
)

BANNED_PLAIN_TERMS = (
    "coefficient", "intervention", "indicator", "kpi", "allocation", "optimi",
    "parameter", "algorithm", "heuristic", "score", "weights", "per-point",
    "snapshot", "variable",
)


def format_inr(crore: Optional[float]) -> Optional[str]:
    """₹ amount in crore, or lakh when under 1 crore (1 crore = 100 lakh)."""
    if crore is None:
        return None
    if crore < 1:
        lakh = crore * 100
        return f"₹{lakh:,.0f} lakh" if lakh >= 1 else f"₹{lakh * 100000:,.0f}"
    decimals = 0 if crore >= 100 else (1 if crore >= 10 else 2)
    text = f"{crore:,.{decimals}f}".rstrip("0").rstrip(".") if decimals else f"{crore:,.0f}"
    return f"₹{text} crore"


def _soft_lower(name: str) -> str:
    """Lower-case a name but keep acronyms/digits intact ('CO2 Emissions' -> 'CO2 emissions')."""
    return " ".join(
        w if (any(c.isdigit() for c in w) or (w.isupper() and len(w) > 1)) else w.lower()
        for w in name.split()
    )


def _plain_unit(unit: str) -> str:
    return (unit or "").replace("CO2e", "CO₂").replace("CO2", "CO₂")


def _plain_implementation_unit(unit: str) -> str:
    labels = {
        "MW_installed": "MW installed",
        "MWh_capacity": "MWh of storage",
        "number_of_vehicles": "vehicles",
        "buses_added": "buses",
        "km_added": "km of route",
        "hectares_protected": "hectares protected",
        "hectares_restored": "hectares restored",
        "hectares_covered": "hectares covered",
        "million_litres_per_year": "million litres/year",
        "trees_planted": "trees",
        "square_metres_covered": "m² covered",
        "households_covered": "households",
        "tonnes_per_year": "tonnes/year",
        "km_infrastructure": "km of infrastructure",
        "population_covered": "people",
    }
    return labels.get(unit, (unit or "").replace("_", " "))


def _plain_amount(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".") if abs(value) < 1000 else f"{value:,.0f}"


def _value_text(value: float, unit: str) -> str:
    """A measure's value in everyday units ('21%', '27.5 °C', '42 out of 100')."""
    amount = _plain_amount(value)
    if unit == "%":
        return f"{amount}%"
    if unit.startswith("index"):
        return f"{amount} out of 100"
    if unit == "°C":
        return f"{amount} °C"
    if unit == "AQI":
        return f"{amount} AQI"
    return f"{amount} {_plain_unit(unit)}"


def _change_text(impact: Dict[str, Any]) -> Optional[str]:
    """How much a measure changes, said the way that is meaningful for its unit."""
    delta, unit = impact.get("absolute_change"), impact.get("unit", "")
    if not delta:
        return None
    way = "lower" if delta < 0 else "higher"
    if unit == "%":
        return f"{_plain_amount(abs(delta))} percentage points {way}"
    if unit == "°C":  # a percentage of a Celsius value has no physical meaning
        return f"{abs(delta):.1f} °C {way}"
    pct = impact.get("percentage_change")
    return f"about {abs(pct):.1f}% {way}" if pct is not None else None


def target_progress(policy: Dict[str, Any]) -> Optional[float]:
    """How much of the target this policy is projected to cover, in % (None when it can't be said)."""
    impact, value = policy.get("primary_impact"), policy.get("target")
    status = (policy.get("target_status") or {}).get("target_status")
    if not impact or value is None or status == "target_unit_incompatible":
        return None
    direction = policy.get("target_direction")
    wants_down = direction in ("decrease", "below", "at_most")
    if policy.get("target_unit") == "percent":
        pct = impact.get("percentage_change")
        if pct is None:
            return None
        moved = pct <= 0 if wants_down else pct >= 0
        if value == 0:
            return 100.0 if status == "projected_target_achieved" else 0.0
        return (abs(pct) / value * 100) if (moved and value) else 0.0
    baseline = impact["baseline"]
    baseline_meets_target = {
        "below": baseline < value,
        "at_most": baseline <= value,
        "above": baseline > value,
        "at_least": baseline >= value,
    }.get(direction, False)
    if baseline_meets_target:
        return 100.0 if status == "projected_target_achieved" else 0.0
    needed = abs(baseline - value)
    if needed == 0:
        if status == "projected_target_achieved":
            return 100.0
        return None
    change = (baseline - impact["projected"]) if wants_down else (impact["projected"] - baseline)
    return max(0.0, change) / needed * 100


def _improved(policy: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [c for c in policy.get("co_benefits", []) if c.get("direction") == "improved" and c.get("indicator") in INDICATOR_REGISTRY]


def rate_impact(policy: Dict[str, Any]) -> Dict[str, Any]:
    """
    Plain impact level from the policy's own modelled numbers — one rule used by
    the cards AND the details page, so they can never disagree:
      * with a target: how much of the target it is projected to cover;
      * without one: how much the main measure is projected to improve;
      * no effect on the main measure but other measures improve: "Indirect".
    Returns level=None only when the policy has no modelled impact at all.
    """
    primary = policy.get("primary_impact")
    status = (policy.get("target_status") or {}).get("target_status")
    progress = target_progress(policy)
    name = (_soft_lower(INDICATOR_REGISTRY[primary["indicator"]]["name"])
            if primary and primary.get("indicator") in INDICATOR_REGISTRY else None)
    if status == "projected_target_achieved":
        return {"level": "High", "progress": progress, "note": "On its own, this policy is projected to meet your target."}
    if progress is not None:
        if progress >= 50:
            level = "Moderate"
        elif progress >= 10:
            level = "Limited"
        else:
            level = "Low"
        tail = "" if progress >= 10 else ", so it would need to be combined with other actions or a larger budget"
        word = "cover about" if progress >= 10 else "cover only about"
        return {"level": level, "progress": progress,
                "note": f"On its own, this policy is projected to {word} {progress:.0f}% of your target{tail}."}
    if primary and name:
        if primary.get("direction") == "improved" and primary.get("percentage_change"):
            pct = abs(primary["percentage_change"])
            level = "High" if pct >= 25 else ("Moderate" if pct >= 10 else "Limited")
            if policy.get("target") is None:
                return {"level": level, "progress": None,
                        "note": f"No target was provided. The model estimates {name} will change by {_change_text(primary)}."}
            return {"level": level, "progress": None,
                    "note": f"It is modelled to improve {name}: {_change_text(primary)}."}
        return {"level": "Low", "progress": None, "note": f"It is not modelled to change {name} noticeably."}
    if _improved(policy):
        return {"level": "Indirect", "progress": None,
                "note": "It does not change your main goal directly, but it is modelled to improve other areas (see the results below)."}
    return {"level": None, "progress": None, "note": None}


def build_results(policy: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Modelled before/after for every measure the policy moves — same numbers the engine calculated."""
    rows = []
    items = ([policy["primary_impact"]] if policy.get("primary_impact") else []) + list(policy.get("co_benefits", []))
    for n, imp in enumerate(items):
        ind = INDICATOR_REGISTRY.get(imp.get("indicator"))
        change = _change_text(imp)
        if not ind or not change:
            continue
        rows.append({
            "label": ind["name"],
            "before": _value_text(imp["baseline"], imp["unit"]),
            "after": _value_text(imp["projected"], imp["unit"]),
            "change": change,
            "better": {"improved": True, "worsened": False}.get(imp.get("direction")),
            "main": n == 0 and bool(policy.get("primary_impact")),
        })
    return rows


def _affects(intervention_id: str, indicator_id: Optional[str]) -> bool:
    if not indicator_id:
        return False
    return any(i["indicator"] == indicator_id for i in INTERVENTION_REGISTRY[intervention_id]["impacts"])


def _join_words(items: List[str]) -> str:
    items = [i.lower() if idx else i for idx, i in enumerate(items)]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


# ============================================================
# QUANTITIES — what, how much, where/who, when, cost, result
# ============================================================
#
# Every number below is either read from the model (the quantity the cost model
# buys with the budget, unit costs, assumed limits, effect assumptions, baselines)
# or worked out from those inputs and the timeline. Anything the model does not
# contain (planting density, survival rate, park area, patrol capacity, ...) is
# NOT estimated: it is listed under "not available" with the information needed.

# (label, unit shown with the number, singular unit for "per ...")
QTY = {
    "solar_expansion": ("Solar capacity to install", "MW", "MW"),
    "wind_energy": ("Wind capacity to install", "MW", "MW"),
    "battery_storage": ("Battery storage to install", "MWh", "MWh"),
    "ev_adoption": ("Electric vehicles to support", "vehicles", "vehicle"),
    "public_transport": ("Buses to add", "buses", "bus"),
    "metro_expansion": ("Metro line to build", "km", "km"),
    "forest_protection": ("Forest area to protect", "hectares", "hectare"),
    "reforestation": ("Land to restore with forest", "hectares", "hectare"),
    "forest_fire_prevention": ("Forest area covered by fire prevention", "hectares", "hectare"),
    "rainwater_harvesting": ("Rainwater to capture", "million litres a year", "million litres a year"),
    "wastewater_recycling": ("Wastewater to recycle", "million litres a year", "million litres a year"),
    "smart_irrigation": ("Farmland to cover", "hectares", "hectare"),
    "urban_tree_planting": ("Trees to plant", "trees", "tree"),
    "cool_roofs": ("Roof area to coat", "square metres", "square metre"),
    "waste_segregation": ("Households to cover", "households", "household"),
    "recycling": ("Recycling capacity", "tonnes a year", "tonne a year"),
    "habitat_restoration": ("Habitat to restore", "hectares", "hectare"),
    "protected_areas": ("Land to formally protect", "hectares", "hectare"),
    "flood_management": ("Flood-control works", "km", "km"),
    "heat_action_plan": ("People covered by the heat plan", "people", "person"),
}

# What we would need to know to give more detail. Shown instead of guessing.
NEEDS = {
    "reforestation": ["Planting density (trees per hectare), to count trees or seedlings", "Expected survival rate, to estimate how many trees will establish", "Maintenance period and care costs"],
    "forest_protection": ["Total forest area at risk (the model only knows today's yearly forest loss)", "Patrol or monitoring capacity (for example hectares per ranger or post), to give patrol coverage", "Which areas are most threatened, to say where to protect"],
    "forest_fire_prevention": ["Fire-prone areas and fire history", "Response capacity (crews, watch posts)"],
    "urban_tree_planting": ["Planting spacing or street length, to give kilometres of tree-lined streets", "Canopy area per tree or park area, to give green-space area", "Survival rate and maintenance period"],
    "habitat_restoration": ["Habitat types and area needed per habitat, since the model has only total area", "Species lists, to name native species"],
    "protected_areas": ["Land parcels, ownership and boundaries", "Monitoring capacity per hectare"],
    "solar_expansion": ["Land or rooftop area needed per MW, to give area", "Capacity factor, to give electricity generated"],
    "wind_energy": ["Site area needed per MW", "Capacity factor, to give electricity generated"],
    "battery_storage": ["Storage duration and daily cycles, to give energy shifted"],
    "ev_adoption": ["Vehicles per charging point, to count charging points", "Mix of vehicle types"],
    "public_transport": ["Route length and bus capacity, to give routes and riders", "Current ridership, to give riders gained"],
    "metro_expansion": ["Station count and ridership forecasts", "Corridor choices"],
    "rainwater_harvesting": ["Catchment area and rainfall, to give the number of structures"],
    "wastewater_recycling": ["Plant capacity and reuse demand, to give the number of plants"],
    "smart_irrigation": ["Farm sizes and crop mix, to give the number of farms"],
    "cool_roofs": ["Average roof area, to give the number of buildings"],
    "waste_segregation": ["Waste produced per household, to give tonnes diverted"],
    "recycling": ["Facility size, to give the number of facilities"],
    "flood_management": ["Drain network data, to give locations to upgrade"],
    "heat_action_plan": ["Population by area and cooling-space capacity, to give the number of cooling spaces"],
}

WHERE_NOT_IN_MODEL = "Not yet in the model: which parts of the city are covered (this needs ward-level land and population data)"


COUNTABLE_UNITS = {"vehicles", "buses", "trees", "households", "people"}


def _qty_text(value: float, unit: str) -> str:
    """Whole numbers for things you count (buses, trees, households); the model's own precision otherwise."""
    if unit in COUNTABLE_UNITS:
        return f"{math.floor(value + 1e-9):,}"
    return _plain_amount(value)


def _loose(value: float) -> str:
    """A rate or share without false precision (208 not 208.33)."""
    value = float(value)
    if abs(value) >= 100:
        return f"{value:,.0f}"
    return f"{value:,.1f}".rstrip("0").rstrip(".") if abs(value) >= 10 else f"{value:,.2f}".rstrip("0").rstrip(".")


def _unit_words(unit: str) -> str:
    """The unit as it reads in a sentence about a CHANGE in a measure."""
    if unit == "%":
        return "percentage points"
    if unit.startswith("index"):
        return "points on the 0–100 scale"
    return _plain_unit(unit)


def _target_indicator(policy: Dict[str, Any]) -> Optional[str]:
    return (policy.get("target_indicator")
            or (policy.get("primary_impact") or {}).get("indicator")
            or (policy.get("target_status") or {}).get("indicator"))


def _headroom(indicator_id: str, effect: str) -> Optional[float]:
    """How far the model lets a measure move before it hits its natural limit (None = no limit)."""
    base, ind = BASELINE.get(indicator_id), INDICATOR_REGISTRY.get(indicator_id)
    if not base or not ind:
        return None
    if effect == "decreases":
        return base["value"]
    if ind["unit"] == "%" or ind["unit"].startswith("index (0-100"):
        return 100.0 - base["value"]
    return None


def _action_role(iid: str, quantity: float, target_id: Optional[str]) -> Dict[str, Any]:
    """Does this action add to the target directly, protect it, or only support it? Taken from the model's effects."""
    impacts = INTERVENTION_REGISTRY[iid]["impacts"]
    primary = next((i for i in impacts if i["is_primary"]), impacts[0])
    p_ind = INDICATOR_REGISTRY.get(primary["indicator"])
    if not target_id or target_id not in INDICATOR_REGISTRY or not p_ind:
        return {"kind": "none", "label": "Helps with its own benefits", "text": "No single goal measure was set, so this action is described by its own main effect."}
    t_ind = INDICATOR_REGISTRY[target_id]
    t_name, p_name = _soft_lower(t_ind["name"]), _soft_lower(p_ind["name"])
    if primary["indicator"] == target_id:
        return {"kind": "direct", "label": "Directly improves your goal",
                "text": f"Its main modelled effect is on {t_name}, the measure you want to change."}
    own = next((i for i in impacts if i["indicator"] == target_id), None)
    if own:
        raw = own["coefficient"] * quantity
        gain = f"{_loose(raw)} {_unit_words(t_ind['unit'])}"
        harm_primary = p_ind["direction"] == "lower_is_better" and t_ind["direction"] == "higher_is_better"
        if harm_primary:
            return {"kind": "protects", "label": "Protects rather than adds",
                    "text": (f"Mainly reduces {p_name}, which protects what already exists rather than adding new {t_name}. "
                             f"The model credits it with only a smaller direct gain in {t_name} (about {gain}).")}
        return {"kind": "supports", "label": "Supports your goal",
                "text": f"Its main effect is on {p_name}. The model also credits it with a smaller direct effect on {t_name} (about {gain})."}
    return {"kind": "indirect", "label": "Helps indirectly",
            "text": f"It does not change {t_name} in the model. It is included for its effect on {p_name} and other benefits."}


def build_quantities(policy: Dict[str, Any], windows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Per action: how much, at what unit cost, how fast, what the model says it achieves, and what it cannot yet say."""
    allocations = {a["intervention_id"]: a for a in policy.get("allocations", [])}
    total = policy.get("total_cost_crore") or 0.0
    target_id = _target_indicator(policy)
    roll_years = max(1, windows[2]["end_year"] - windows[1]["start_year"] + 1)
    roll_span = f"{windows[1]['start_year']}–{windows[2]['end_year']}"
    out = []
    for iid in [i for i in policy.get("interventions", []) if i in QTY and i in allocations]:
        label, unit, one = QTY[iid]
        definition = INTERVENTION_REGISTRY[iid]
        alloc = allocations[iid]
        qty, cost = alloc["quantity"], alloc.get("cost_crore") or 0.0
        metrics, warnings = [], []

        metrics.append({"label": label, "value": f"{_qty_text(qty, unit)} {unit}", "basis": "worked out from the budget and the unit cost"})
        metrics.append({"label": "Estimated cost", "value": f"{format_inr(cost)}" + (f" ({cost / total * 100:.0f}% of the policy)" if total else ""),
                        "basis": "quantity × unit cost"})
        metrics.append({"label": f"Cost per {one}", "value": format_inr(definition["cost_per_unit_crore"]),
                        "basis": "model assumption, not a quote"})
        metrics.append({"label": "Share of the model's assumed upper limit",
                        "value": f"{qty / definition['max_quantity'] * 100:.0f}% of {_plain_amount(definition['max_quantity'])} {unit}",
                        "basis": "quantity ÷ the model's assumed limit (not a measured local limit)"})
        pace = (f"about {_loose(qty / roll_years)} {unit} added in each year of roll-out ({roll_span})" if " a year" in unit
                else f"about {_loose(qty / roll_years) if unit not in COUNTABLE_UNITS else format(math.floor(qty / roll_years), ',')} {unit} per year ({roll_span})")
        metrics.append({"label": "Pace if spread evenly over trial and roll-out",
                        "value": pace,
                        "basis": "worked out from the quantity and the timeline"})

        # what the model says the main effect is, and where it hits its limit
        impacts = definition["impacts"]
        primary = next((i for i in impacts if i["is_primary"]), impacts[0])
        p_ind = INDICATOR_REGISTRY.get(primary["indicator"])
        base = BASELINE.get(primary["indicator"])
        if p_ind and base:
            p_name = _soft_lower(p_ind["name"])
            raw = primary["coefficient"] * qty
            room = _headroom(primary["indicator"], primary["effect_type"])
            capped = room is not None and raw > room * 1.0001
            effective = min(raw, room) if room is not None else raw
            sign = "lower" if primary["effect_type"] == "decreases" else "higher"
            metrics.append({"label": f"Starting point for {p_name}", "value": _value_text(base["value"], p_ind["unit"]),
                            "basis": "model baseline for the city"})
            metrics.append({"label": f"Main modelled effect on {p_name}",
                            "value": (f"removes all of today's {_value_text(base['value'], p_ind['unit'])}" if capped and primary["effect_type"] == "decreases"
                                      else f"about {_loose(effective)} {_unit_words(p_ind['unit'])} {sign}"),
                            "basis": "the model's effect assumption × the quantity"})
            if capped:
                needed = room / primary["coefficient"]
                warnings.append(
                    f"On its own, the model needs only about {_plain_amount(needed)} {unit} to "
                    + ("remove all of today's " if primary["effect_type"] == "decreases" else "reach the top of the scale for ")
                    + f"{p_name}. This plan uses {_plain_amount(qty)} {unit}, so the extra gives no further modelled change in {p_name}. "
                    "Consider whether the effect assumption is realistic before relying on this figure.")

        if qty >= definition["max_quantity"] * 0.999:
            warnings.append(
                f"This uses the model's whole assumed upper limit ({_plain_amount(definition['max_quantity'])} {unit}). "
                "The model cannot plan more of this action, so any remaining budget is not spent on it.")
        role = _action_role(iid, qty, target_id)
        out.append({
            "action": PLAIN[iid]["theme"], "headline": f"{label}: {_qty_text(qty, unit)} {unit}",
            "cost": format_inr(cost), "role": role, "metrics": metrics, "warnings": warnings,
            "not_available": NEEDS.get(iid, []),
        })
    return out


def build_citizen_summary(policy: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Plain-language view of ONE policy for citizens and decision-makers.
    Read-only over the stored policy: cost, timeline, results and ranking come
    from the policy's own calculated data; wording per action is generic.
    Sections without data are omitted or say "Not available".
    """
    context = context or {}
    city = context.get("city")
    ids = [i for i in policy.get("interventions", []) if i in PLAIN]
    allocations = {a["intervention_id"]: a for a in policy.get("allocations", [])}
    timeline = policy.get("timeline") or {}
    start = timeline.get("start_year") or date.today().year
    deadline = timeline.get("deadline_year")
    years = timeline.get("years_available")
    total, budget = policy.get("total_cost_crore"), policy.get("budget")
    themes = [PLAIN[i]["theme"] for i in ids]
    multi = len(ids) > 1
    primary = policy.get("primary_impact")
    focus = _soft_lower(INDICATOR_REGISTRY[primary["indicator"]]["name"]) if primary and primary.get("indicator") in INDICATOR_REGISTRY else None
    rating = rate_impact(policy)
    results = build_results(policy)

    # WHY THIS POLICY? (2-4 sentences)
    why_this: List[str] = []
    if policy.get("objective"):
        why_this.append(f"Your goal: {policy['objective']}.")
    if themes:
        why_this.append(f"This policy responds with {_join_words(themes)}. " + PLAIN[ids[0]]["what"])
    if focus:
        why_this.append(f"It matters because it aims to improve {focus}, which affects health, daily life and the city's climate goals.")
    elif results:
        why_this.append("It matters because it improves several areas that affect health and daily life, shown under Expected results.")

    # WHAT WILL IT DO
    does: List[str] = []
    for i in ids:
        for line in PLAIN[i]["does"]:
            if line not in does:
                does.append(line)

    # HOW WILL IT BE IMPLEMENTED — timing depends on the kind of action and the deadline
    blend = _blend_shares(ids, allocations)
    windows = _phase_windows(
        start,
        years,
        (
            blend["shares"][0] * 0.6,
            blend["shares"][0] * 0.4,
            blend["shares"][1],
            blend["shares"][2],
            blend["shares"][3],
        ),
    )
    steps = []
    for index, title in enumerate(PLAIN_PHASES):
        w = windows[index]
        label = f"{w['start_year']}" if w["start_year"] == w["end_year"] else f"{w['start_year']}–{w['end_year']}"
        if index in (0, 2, 3):
            step_index = {0: 0, 2: 1, 3: 2}[index]
            actions = [(f"{PLAIN[i]['theme']}: " if multi else "") + PLAIN[i]["steps"][step_index] for i in ids]
        elif index == 1:
            actions = [
                (f"{PLAIN[i]['theme']}: " if multi else "")
                + "Confirm suitable sites, required equipment, staffing and local approvals before procurement."
                for i in ids
            ]
        else:
            actions = ["Track results every year and share them openly", "Replace what fails and adjust the plan using what has been learned"]
        steps.append({"step": index + 1, "title": title, "when": label, "actions": actions})

    # COST
    cost = {"headline": format_inr(total) or "Not available", "breakdown": [],
            "note": "These are planning estimates, not final quotes. Real prices may differ."}
    if total is not None:
        if budget is None:
            cost["budget_note"] = "No budget was set, so this is an estimate of what the policy would cost."
        elif total <= budget + FEASIBILITY_EPS:
            cost["budget_note"] = f"Fits within your budget of {format_inr(budget)}."
        else:
            cost["budget_note"] = f"Goes above your budget of {format_inr(budget)}."
        for i in ids:
            if i in allocations and allocations[i].get("cost_crore") is not None:
                cost["breakdown"].append({"item": PLAIN[i]["theme"], "amount": format_inr(allocations[i]["cost_crore"])})

    # TIMELINE
    note = "Phases are indicative and should be firmed up in the planning stage."
    if years:
        timeline_out = {"headline": f"About {years} year{'s' if years != 1 else ''} ({start}–{deadline})", "note": "Planned to finish by your deadline. " + note}
    elif deadline:
        timeline_out = {"headline": f"Finish by {deadline}", "note": note}
    else:
        timeline_out = {"headline": f"About {DEFAULT_HORIZON_YEARS} years ({start}–{start + DEFAULT_HORIZON_YEARS - 1})",
                        "note": "No deadline was given, so a 10-year window is used for illustration."}
    if PACE_NOTES.get(blend["dominant"]):
        timeline_out["note"] += " " + PACE_NOTES[blend["dominant"]]

    # EXPECTED IMPACT / RESULTS
    est = (policy.get("target_status") or {}).get("required_budget_estimate_crore")
    impact: Dict[str, Any] = {"headline": rating["level"] or "Not available", "target_note": rating["note"]}
    if est and (policy.get("target_status") or {}).get("target_status") == "projected_target_not_achieved":
        impact["budget_hint"] = f"A rough estimate suggests that reaching the full target could need around {format_inr(est)}."
    caution = "Modelled estimates based on simplified planning assumptions, not guaranteed real-world outcomes."
    if any(r["after"].startswith("0 ") for r in results):
        caution += " Where a result reaches zero, the model has hit its limit; read it as 'largely removed in the model', not a literal guarantee."
    if any(r["label"].lower().startswith("average temperature") for r in results):
        caution += " The temperature figure is a simplified city-wide estimate; real cooling will vary with where and how it is carried out."

    # WHO BENEFITS (specific to the actions in this policy)
    who: List[str] = []
    for i in ids:
        for g in PLAIN[i]["who"]:
            if g not in who:
                who.append(g)

    # TRADE-OFFS: benefits from the modelled results, limitations from the actions and the numbers
    benefits = []
    for item in ([primary] if primary else []) + _improved(policy):
        ind = INDICATOR_REGISTRY.get(item.get("indicator")) if item else None
        if ind and item.get("direction") == "improved":
            verb = "Reduces" if ind["direction"] == "lower_is_better" else "Improves"
            line = f"{verb} {_soft_lower(ind['name'])}"
            if line not in benefits:
                benefits.append(line)
    limitations: List[str] = []
    progress = rating.get("progress")
    if progress is not None and progress < 100:
        limitations.append(f"On its own it covers about {progress:.0f}% of your target.")
    if total is not None and budget and total >= budget * 0.999:
        limitations.append("It uses the whole budget, leaving no room for cost overruns.")
    if blend["dominant"] == "grow":
        limitations.append("Benefits build up slowly, because trees and habitats take years to mature.")
    for i in ids:
        for w in PLAIN[i]["watch"]:
            if w not in limitations:
                limitations.append(w)
    limitations.append("Costs and results are estimates from planning assumptions, to be re-checked once detailed planning starts.")

    # WHY WAS THIS SUGGESTED?
    ranking = policy.get("ranking") or {}
    why: List[str] = []
    if ranking.get("reason"):
        why.append(ranking["reason"])
    if policy.get("objective"):
        why.append(f"Your goal: {policy['objective']}.")
    direct = [PLAIN[i]["theme"] for i in ids if _affects(i, (primary or {}).get("indicator"))]
    indirect = [PLAIN[i]["theme"] for i in ids if i not in [x for x in ids if _affects(x, (primary or {}).get("indicator"))]]
    if focus and direct:
        why.append(f"{_join_words(direct)} directly {'help' if len(direct) > 1 else 'helps'} improve {focus}.")
    if focus and indirect:
        why.append(f"{_join_words(indirect)} support{'' if len(indirect) > 1 else 's'} your goal indirectly, through other benefits.")
    if total is not None and budget is not None:
        why.append(f"Its estimated cost of {format_inr(total)} {'fits within' if total <= budget + FEASIBILITY_EPS else 'is above'} your budget of {format_inr(budget)}.")
    elif total is not None:
        why.append("You did not set a budget, so the cost shown is an estimate.")
    if deadline:
        why.append(f"The work is scheduled to finish by {deadline}.")
    if city:
        why.append(f"It is planned for {city}.")
    if policy.get("strategy") == "user_requested":
        why.append("It contains exactly the actions you asked for.")

    quantities = build_quantities(policy, windows) if allocations else []
    first_result = next((r for r in results if r.get("main")), results[0] if results else None)
    glance = [
        {"question": "What will be done?", "answer": [q["action"] for q in quantities] or ([x for x in themes] or ["Not available"])},
        {"question": "How much?", "answer": [q["headline"] for q in quantities] or ["Not available"]},
        {"question": "Where and who?", "answer": [
            (f"In {city}." if city else "City not stated.") + " " + WHERE_NOT_IN_MODEL + ".",
            "Likely to benefit: " + "; ".join(who[:3]) if who else "Not available"]},
        {"question": "When?", "answer": [timeline_out["headline"]] + (
            [f"Pilot and rollout: {windows[2]['start_year']}–{windows[3]['end_year']}"] if allocations else [])},
        {"question": "How much will it cost?", "answer": [cost["headline"]] + ([cost["budget_note"]] if cost.get("budget_note") else [])},
        {"question": "What result is expected?", "answer": [
            f"Expected impact: {impact['headline']}"] + ([f"{first_result['label']}: {first_result['before']} → {first_result['after']}"] if first_result else [])},
        {"question": "What are the trade-offs?", "answer": limitations[:2] or ["Not available"]},
    ]

    card = policy.get("card") or {}
    return {
        "at_a_glance": glance,
        "quantities": quantities,
        "title": policy.get("name") or policy.get("title"),
        "one_liner": policy.get("description"),
        "in_short": _join_words(themes) if themes else None,
        "approach": card.get("approach"),
        "rank": ranking.get("rank"),
        "why_this": why_this,
        "what_it_does": does,
        "how_implemented": steps,
        "cost": cost,
        "timeline": timeline_out,
        "impact": impact,
        "results": results,
        "results_note": caution,
        "who_benefits": who,
        "benefits": benefits,
        "limitations": limitations,
        "why_suggested": why,
    }


FEASIBILITY_EPS = 1e-9


# ============================================================
# OPTIONAL LOCAL OLLAMA EXPLANATION (never replaces policy facts or implementation steps)
# ============================================================

def _numbers_in(text: str) -> set:
    return set(re.findall(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])", text))


def enrich_implementation_plan_with_ollama(plan: Dict[str, Any], policy: Dict[str, Any], requirement: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Use Ollama only for a checked mechanism summary; deterministic playbooks own the plan."""
    generated = plan.setdefault("generated_by", {})
    try:
        from app.copilot import call_ollama_json, _ollama_enabled
        if not _ollama_enabled():
            generated["ollama_plan_status"] = "unavailable"
            return plan
        interventions = plan.get("how_it_works", [])
        context = [{"name": item.get("name"), "mechanism": item.get("mechanism")} for item in interventions]
        if {"waste_segregation", "recycling"}.issubset(set(policy.get("interventions", []))):
            context.append({"name": "Combined approach", "mechanism": "Household separation supplies cleaner wet and dry streams for recycling and buyer handling."})
        prompt = (
            "Write JSON {\"how_it_works\": string}. In one or two plain-language sentences, "
            "explain only the supplied intervention mechanisms. Do not add numbers, targets, "
            "costs, locations, timelines, claims of success, or other actions.\n" +
            json.dumps(context, ensure_ascii=False)
        )
        reply = call_ollama_json(prompt, temperature=0.1, max_output_tokens=200)
        text = reply.get("how_it_works")
        expected_terms = [item.get("name", "").lower() for item in interventions]
        if not isinstance(text, str) or not text.strip() or len(text) > 500 or _numbers_in(text):
            raise ValueError("Invalid Ollama mechanism summary")
        # Require the generated explanation to retain at least one concrete mechanism anchor.
        anchors = [word for item in interventions for word in re.findall(r"[a-z]{5,}", item.get("mechanism", "").lower())]
        if anchors and not any(anchor in text.lower() for anchor in anchors):
            raise ValueError("Ollama summary did not describe supplied mechanisms")
        plan["executive_summary"]["how_it_works"] = text.strip()
        generated["method"] = "deterministic_playbooks_with_ollama_explanation"
        generated["ollama_plan"] = True
        generated["ollama_plan_status"] = "generated"
    except Exception as exc:
        logger.warning("Ollama plan explanation failed for policy %s: %s", policy.get("policy_id"), type(exc).__name__)
        generated["ollama_plan"] = False
        generated["ollama_plan_status"] = "failed"
    return plan


