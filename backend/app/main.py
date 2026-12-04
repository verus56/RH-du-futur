import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import load_settings
from app.db import create_db_and_tables
from app.health import router as health_router
from app.middleware_rate_limit import RateLimitMiddleware
from app.routes.candidats import router as candidats_router
from app.routes.decisions import router as decisions_router
from app.routes.entretien import router as entretien_router
from app.routes.evaluation import router as evaluation_router
from app.routes.kanban_actions import router as kanban_router
from app.routes.offres import router as offres_router
from app.services.llm_client import register_llm_error_handlers


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not logging.getLogger().handlers:  # uvicorn ne configure pas les loggers applicatifs
        logging.basicConfig(level=logging.INFO)
    logging.getLogger("app").setLevel(logging.INFO)
    create_db_and_tables()
    yield


def create_app() -> FastAPI:
    settings = load_settings()
    app = FastAPI(
        title="RH du futur - API",
        description=(
            "API de pré-qualification des candidatures : analyse des CV, pré-entretien, "
            "évaluation finale et Tableau Kanban. Les décisions restent celles du recruteur."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_middleware(RateLimitMiddleware, limit=30, window_s=60.0)
    register_llm_error_handlers(app)
    app.include_router(health_router)
    app.include_router(offres_router)
    app.include_router(candidats_router)
    app.include_router(decisions_router)
    app.include_router(kanban_router)
    app.include_router(entretien_router)
    app.include_router(evaluation_router)

    @app.get("/")
    def root() -> dict[str, str]:
        """Point d'entrée de l'API : confirme que le backend est démarré."""
        return {"service": "rh-du-futur-backend", "status": "ok"}

    return app


app = create_app()
