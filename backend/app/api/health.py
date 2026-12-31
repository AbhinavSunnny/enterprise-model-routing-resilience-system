"""Liveness and readiness endpoints for the routing gateway."""
from fastapi import APIRouter, Response

from app.core.config import settings
from app.routing.router import routing_manager

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check():
    return {"status": "healthy", "service": settings.APP_NAME}


@router.get("/live")
def liveness_check():
    return {"status": "alive"}


@router.get("/ready")
def readiness_check(response: Response):
    status = routing_manager.status()
    services = status.get("services", {})
    healthy = [item for item in services.values() if item.get("health") == "healthy"]
    all_healthy = bool(services) and len(healthy) == len(services)
    ready = bool(healthy)
    if not ready:
        response.status_code = 503
    return {
        "status": "ready" if ready else "not_ready",
        "degraded": ready and not all_healthy,
        "routing_status": status.get("status", "unknown"),
        "services": services,
    }
