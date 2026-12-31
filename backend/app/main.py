"""FastAPI application for model routing and resilience."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.metrics import router as metrics_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.core.middleware import RequestTrackingMiddleware
from app.routing.api import router as routing_router
from app.routing.router import routing_manager

setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting %s", settings.APP_NAME)
    yield
    routing_manager.close()
    logger.info("Shutting down %s", settings.APP_NAME)


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.API_VERSION,
    debug=settings.DEBUG,
    lifespan=lifespan,
)
app.add_middleware(RequestTrackingMiddleware)
app.include_router(health_router)
app.include_router(metrics_router)
app.include_router(routing_router)


@app.get("/")
async def root():
    return {
        "service": settings.APP_NAME,
        "status": "running",
        "capabilities": [
            "health-aware-routing",
            "least-loaded-selection",
            "automatic-failover",
            "circuit-breaker-recovery",
            "model-comparison",
            "idempotency",
            "routing-audit",
        ],
    }
