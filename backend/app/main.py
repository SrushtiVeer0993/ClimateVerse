from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.ollama_client import OllamaError, check_ollama, ollama_model
from app.database import Base, engine
from app import models
from app.routers import auth, cities, copilot, scenarios, policies, simulation, agents, dashboard, digital_twin
from app.routers import climate_knowledge
from app.routers import policy_engine_v2
from app.routers import simulation_v2
from app.routers import agents_v2
from app.routers import impact_tradeoff_v2
from app.routers import scenarios_v2
from app.routers import policies_v2
from app.routers import simulations_v2
from app.routers.misc import employment_router, economy_router, citizen_router, reports_router

app = FastAPI(
    title="ClimateVerse API",
    description="Agentic AI-Powered Living Climate Digital Twin & Decision Intelligence Platform. "
                 "DEMO_MODE uses synthetic Pune data and deterministic rule-based agents — no external "
                 "API keys required.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)
    try:
        from app.seed import seed
        seed()
    except Exception as e:
        print(f"Seed skipped/failed (may already exist): {e}")

    try:
        from app.climate_knowledge.seed import seed_climate_knowledge
        seed_climate_knowledge()
    except Exception as e:
        print(f"Climate knowledge seed skipped/failed: {e}")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/config")
def config():
    try:
        check_ollama()
        local_model_connected = True
        local_model_error = None
    except OllamaError as exc:
        local_model_connected = False
        local_model_error = str(exc)
    return {
        "demo_mode": settings.DEMO_MODE,
        "app_name": settings.APP_NAME,
        "has_llm_key": local_model_connected,  # legacy compatibility: true when local AI is ready
        "has_local_model": local_model_connected,
        "llm_provider": "ollama",
        "local_model": ollama_model(),
        "local_model_connected": local_model_connected,
        "local_model_error": local_model_error,
        "copilot_ollama_enabled": settings.COPILOT_USE_OLLAMA,
    }


app.include_router(auth.router)
app.include_router(cities.router)
app.include_router(copilot.router)
app.include_router(scenarios.router)
app.include_router(policies.router)
app.include_router(simulation.router)
app.include_router(agents.router)
app.include_router(agents.debate_router)
app.include_router(dashboard.router)
app.include_router(digital_twin.router)
app.include_router(climate_knowledge.router)
app.include_router(policy_engine_v2.router)
app.include_router(simulation_v2.router)
app.include_router(agents_v2.router)
app.include_router(impact_tradeoff_v2.router)
app.include_router(scenarios_v2.router)
app.include_router(policies_v2.router)
app.include_router(simulations_v2.router)
app.include_router(employment_router)
app.include_router(economy_router)
app.include_router(citizen_router)
app.include_router(reports_router)
