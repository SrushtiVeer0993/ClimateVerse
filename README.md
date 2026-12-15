# 🌍 ClimateVerse

**Simulate Today. Protect Tomorrow.**

An agentic AI-powered living climate digital twin & decision intelligence
platform. Define a climate goal, generate and rank policies, simulate their
impact across the available policy years, watch specialist AI agents debate
trade-offs, and explore Pune's modeled future in an interactive 3D view built
from open geographic data.

> **Climate-planning Copilot and Debate use fast deterministic responses by default. Set `COPILOT_USE_OLLAMA=true` for Copilot or `DEBATE_USE_OLLAMA=true` for slower local Ollama/Qwen reviews.**
> ClimateVerse ships with a complete synthetic ("DEMO DATA") dataset for
> Pune, Maharashtra, and deterministic rule-based planning. Debate reviews
> use deterministic, evidence-based review by default; local Ollama is opt-in.

---

## Requirements

- **Windows 10/11** (macOS/Linux also work — see "Local development" below)
- **Docker Desktop** (recommended, easiest path), **or**
- **Python 3.11+** and **Node.js 18+** for the no-Docker fallback

---

## Quick start (Docker — recommended)

```bat
setup.bat
run.bat
```

Or manually:

```bash
docker compose up --build
```

Then open:

| Service      | URL                          |
|--------------|-------------------------------|
| Frontend     | http://localhost:3000        |
| Backend API  | http://localhost:8000        |
| Swagger docs | http://localhost:8000/docs   |

Stop everything with `stop.bat` or `docker compose down`.

### Demo login

```
Email:    demo@climateverse.local
Password: ClimateVerse@123
```

The demo account, Pune city data, and a fully-simulated "Pune Carbon Neutral
2045" scenario (with 8 ranked policies, agent outputs, a debate transcript,
and employment/economy/citizen impact data) are created automatically on
first startup — nothing to configure.

---

## Quick start (no Docker)

If Docker isn't available, `setup.bat` automatically falls back to a local
Python + Node setup. Manually:

```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux
pip install -r requirements.txt
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Then visit http://localhost:3000.

---

## What's inside

```
ClimateVerse/
├── frontend/          Next.js + TypeScript + Tailwind + Three.js app
├── backend/            FastAPI + SQLAlchemy + SQLite backend
├── database/            SQL schema reference (see below)
├── scripts/              PowerShell scripts, DB seed helper
├── docs/                   FORMULAS.md — documented simulation formulas
├── tests/                    (backend tests live in backend/tests)
├── docker-compose.yml
├── .env.example
├── setup.bat / run.bat / stop.bat
└── README.md
```

### Backend (`backend/`)

FastAPI + SQLAlchemy, with:
- 23 database tables (users, cities, districts, buildings, roads, forests,
  water bodies, industries, energy/transport systems, scenarios, policies,
  simulation runs/years, agent outputs, debates, disasters, employment /
  economic / citizen impacts, reports, data sources, audit logs).
- **SQLite by default** — zero external database setup. The schema is
  created automatically via SQLAlchemy `create_all()` on startup (see
  `database/schema.sql` for the reference DDL if you want to inspect the
  shape, or to port to PostgreSQL/PostGIS).
- A transparent, documented year-by-year **simulation engine**
  (`app/simulation.py`) — see `docs/FORMULAS.md`.
- A **policy generation & ranking engine** (`app/policy_engine.py`) using
  weighted multi-criteria scoring across 10 policy templates.
- A **rule-based, deterministic multi-agent system**
  (`app/agents.py`) — Climate, Forest, Transport, Energy, Water, Industry,
  Citizen, Economy, Policy, Disaster, and Coordinator agents, each producing
  structured JSON (recommendation, metrics, risks, confidence).
- A **disaster simulation engine** (flood, heatwave, wildfire, drought).
- **Employment / economic / citizen impact calculators**.
- A **report generator** producing Markdown, HTML, and PDF output across 8
  report templates (Executive Summary, ESG Report, Government Proposal, etc).
- A **demo climate copilot** (`app/copilot.py`) that parses natural-language
  goals ("Make Pune carbon neutral by 2045") into structured parameters using
  deterministic keyword/entity extraction — no LLM required.
- Automatic seeding of a complete Pune demo dataset on first startup
  (`app/seed.py`).

### Frontend (`frontend/`)

Next.js 14 (App Router) + TypeScript + Tailwind + TanStack Query + Framer
Motion + Three.js / React Three Fiber / Drei for the 3D digital twin +
Recharts for charts. Routes:

```
/                  Landing page
/login /register   Auth
/dashboard         Scenario overview + ranked policies
/copilot           AI Climate Copilot chat
/policy-designer   Generate & rank policies
/scenario          Interactive scenario builder (14 intervention sliders)
/digital-twin      Open geographic map and 3D terrain
/digital-twin/future/[policyId]  Policy-specific 3D future timeline and impacts
/debate            Multi-agent AI Debate Room
/comparison        Side-by-side / radar comparison of top policies
/disasters          Flood / heatwave / wildfire / drought simulation
/employment        Employment impact analyzer
/economy           Economic impact analyzer
/citizen-impact    Citizen impact analyzer
/reports           Generate & download Markdown/HTML/PDF reports
/settings          Account & demo-mode status
```

---

### Pune geographic view and data provenance

The Phase 1 3D prototype uses the bounded Kasba Peth–Shaniwar Wada heritage
core, not the full Pune Municipal Corporation area:
`18.511–18.528°N, 73.846–73.866°E` (about 2.1 km east–west by 1.9 km
north–south). A live OpenStreetMap coverage check on 2026-12-09 found 5,215
closed building ways, 1,155 highway ways, 19 green-area ways, 11 water ways,
and 534 mapped `natural=tree` nodes. The extract contained 35 `height` tags
and 23 `building:levels` tags; 31 and 19 respectively parse as numeric
building-height values. All remaining building heights are clearly labelled
illustrative. Counts can change as OSM is edited. Bounds, current counts, and
data-source attribution are visible in both Digital Twin views. See
[docs/DIGITAL_TWIN_PHASE_1.md](docs/DIGITAL_TWIN_PHASE_1.md) for implementation,
coverage, and cache details.

The 3D view renders individual OSM building footprints, width-aware road
surfaces, separate mapped green/water surfaces, mapped tree points, and
procedural illustrative trees only inside mapped green polygons. Building
meshes and road classes are batched, and trees are instanced for laptop-class
rendering. NASA SRTM 90m elevation sampled through the free OpenTopoData API
remains the generalized terrain foundation; it is not engineering-grade local
terrain.

The repository includes a genuine OSM XML extract at
`backend/geography_data/pune-kasba-peth.osm` for this bounded area, downloaded
2026-12-09; it loads without external vector services. Set
`CLIMATEVERSE_OSM_CACHE_FILE` to replace it. If no matching local extract is
available, retrieval tries configured and fallback Overpass services, then the
free official OSM Map API. Successful responses are persisted under
`backend/data/geography-cache/` (override with
`CLIMATEVERSE_GEOGRAPHY_CACHE_DIR`) and reused when services are unavailable.
Cache data is not invented; if no valid live or cached extract is available,
the UI reports that vector geometry is unavailable. OSM is © OpenStreetMap
contributors, ODbL 1.0.

The local policy simulators and Ollama integration remain unchanged. Current
policy simulations produce city-level annual indicators only: they do not
include intervention coordinates, ward-level outputs, or validated local
impact surfaces. Policy/domain mappings are generated from the intervention
registry and shown as labelled city-wide modeled overlays, never as fabricated
facility markers. The comparison panel continues to show baseline and
projected values for each selected simulation year.

Generated policies can also be opened in **Explore 3D Future**. The dedicated
timeline view requests the selected policy's annual baseline and projected
indicator values from the existing simulation engine, together with its saved
interventions, scenario budget, estimated policy cost, and deadline. Playback
uses those simulated years directly; it does not interpolate between years.
Registered indicator-to-domain mappings drive translucent, configurable
city-level color washes on the terrain mesh. Their intensity follows the
selected year's modeled difference relative to the strongest difference in
that policy's timeline. These washes are illustrative overlays across the
displayed map extent, not measured land-cover changes, project footprints, or
facility locations. No building, road, solar-installation, or ward geometry is
modified or fabricated. If a policy has no changed registered indicator in a
year, the geographic scene remains unchanged and the UI says why.

## Demo mode

`DEMO_MODE=true` (the default) means:

- All city data (Pune) is **clearly-labeled synthetic DEMO DATA** — you'll
  see a "● DEMO DATA" badge throughout the UI.
- Climate-planning Copilot uses its built-in deterministic helper by default for fast responses. Set `COPILOT_USE_OLLAMA=true` to enable Ollama for Copilot parsing and general chat.
- Policy explanations retain Ollama integration. Debate uses its fast evidence-based fallback by default; set `DEBATE_USE_OLLAMA=true` to enable local Ollama specialist reviews.

### Local AI model

ClimateVerse can use Ollama on your computer for Copilot parsing (when opted
in), policy explanations, and Debate specialist reviews (when opted in). Install Ollama, start
it, and download the configured model once. Copilot fallback responses do not
need a running model.


---

## API

Full interactive documentation: **http://localhost:8000/docs**

Key endpoints:

```
POST /api/auth/register            POST /api/auth/login          GET /api/auth/me
GET  /api/cities                   GET  /api/cities/{id}
POST /api/copilot/analyze
POST /api/scenarios                GET  /api/scenarios           GET /api/scenarios/{id}
POST /api/policies/generate        POST /api/policies/optimize
GET  /api/policies/scenario/{id}   GET  /api/policies/{id}
POST /api/simulation/run           GET  /api/simulation/{id}     GET /api/simulation/{id}/year/{year}
POST /api/agents/run               POST /api/debate/run          GET /api/debate/{id}
GET  /api/dashboard/{scenario_id}
GET  /api/digital-twin/{city_id}?year=2040
POST /api/employment/analyze
POST /api/economy/analyze
POST /api/citizen/analyze
POST /api/reports/generate         GET  /api/reports/{id}        GET /api/reports/{id}/download
GET  /health                       GET  /api/config
```

---

## Environment variables

See `.env.example` for the full list with inline comments. Everything has a
safe default — you do not need to create a `.env` file to run ClimateVerse.

| Variable | Default | Purpose |
|---|---|---|
| `DEMO_MODE` | `true` | Use synthetic data + deterministic agents |
| `DATABASE_URL` | `sqlite:///./climateverse.db` | Database connection string |
| `JWT_SECRET` | demo value | JWT signing secret (change for real deployments) |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Address of Ollama running on your computer |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Local model used by policy explanations and Debate; also Copilot when opted in |
| `COPILOT_USE_OLLAMA` | `false` | Opt into Ollama for Copilot parsing and general chat; false uses the fast deterministic helper |
| `DEBATE_USE_OLLAMA` | `false` | Opt into slower Ollama specialist reviews for Debate; false uses the fast evidence-based fallback |
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Time to wait for one model reply |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Frontend → backend URL |

### Set up the local AI model

Install Ollama separately, start its local service, then pull the configured
model once (the application never downloads models automatically):

```powershell
ollama pull qwen2.5:3b
cd backend
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

The Settings page shows whether Ollama is running and the configured model is
available. Start Ollama or install the model with the command above if needed;
ClimateVerse does not download models automatically. To enable Ollama specifically
for Copilot, set `COPILOT_USE_OLLAMA=true` in `.env` and restart the backend.

When running with Docker Compose, Ollama still runs on the host. The backend
container connects through `host.docker.internal:11434` by default, and Compose
passes `OLLAMA_MODEL` from `.env` (default `qwen2.5:3b`). If Ollama uses a
different host address, set `OLLAMA_BASE_URL_DOCKER` in `.env`. After changing
the Compose settings, recreate the backend with `docker compose up --build -d`.

---

## Testing

```bash
cd backend
.venv\Scripts\activate      # or: source .venv/bin/activate
pytest tests/ -v
```

`tests/test_demo_mode.py` verifies local workflows such as auth, scenarios,
policy generation/ranking, simulation, disaster simulation, and report
generation without API keys. Debate uses a deterministic evidence review by
default; set `DEBATE_USE_OLLAMA=true` in `.env` and restart the backend to opt
into slower local model-backed specialist reviews.

---

## Data & accuracy

**ClimateVerse demo simulations use transparent simplified models and
synthetic data unless live datasets are configured. This is a
decision-support prototype, not a certified scientific forecasting system.**

All Pune geography, population, infrastructure, and climate figures are
procedurally generated demo data inspired by publicly known facts about
Pune (approximate population, districts, the Mula-Mutha river, etc.) — they
are not sourced from live sensors or official statistics. Every simulation
formula is documented in `docs/FORMULAS.md` so results are explainable, not
opaque.

---

## Troubleshooting

**Docker: "port already in use"** — another process is using 3000 or 8000.
Stop it, or edit the port mappings in `docker-compose.yml`.

**Backend fails to start locally** — make sure you're using Python 3.11+
and have activated the virtual environment before `pip install`.

**Frontend build fails on fonts** — the app uses system font stacks (no
Google Fonts network dependency), so this shouldn't occur; if you've
customized `app/layout.tsx` to use `next/font/google`, ensure you have
outbound internet access or revert to system fonts.

**"No API keys required" but I see a key warning** — that's expected and
informational only (`has_llm_key: false` in Settings); the app is fully
functional without any key.

**Resetting demo data** — delete `backend/climateverse.db` (or the
`climateverse_data` Docker volume) and restart; it will reseed automatically.

---

## License / attribution

This is a decision-support prototype built for demonstration purposes. City
geometry is procedurally generated demo data, not licensed GIS data.
