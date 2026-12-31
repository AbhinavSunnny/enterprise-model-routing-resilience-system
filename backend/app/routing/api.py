"""Public Model Routing & Resilience request-routing API with duplicate-request protection."""
import re
from fastapi import APIRouter, Header, HTTPException, Query, Request

from app.core.config import settings
from app.monitoring.audit import audit_store
from app.routing.idempotency import IdempotencyConflict, IdempotencyStore
from app.routing.router import (
    RoutingContractError, RoutingUnavailable, routing_manager,
)
from app.schemas import PredictionInput

router = APIRouter(prefix="/routing", tags=["Model Routing Resilience"])
idempotency_store = IdempotencyStore(
    settings.ROUTING_IDEMPOTENCY_DB_PATH,
    stale_after_seconds=settings.ROUTING_IDEMPOTENCY_STALE_SECONDS,
)
_KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _audit_replay(request_id: str | None, key: str):
    try:
        audit_store.record_event(
            "routing_idempotency_replay",
            model_name=None,
            detail={"idempotency_key": key},
            request_id=request_id,
        )
    except Exception:
        # Replay remains safe even when auxiliary audit persistence is down.
        pass


@router.post("/predict")
def route_prediction(
    request: Request,
    payload: PredictionInput,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    request_id = getattr(request.state, "request_id", None)
    body = payload.model_dump()
    if idempotency_key is not None:
        if not _KEY_RE.fullmatch(idempotency_key):
            raise HTTPException(status_code=400, detail="Invalid Idempotency-Key format")
        try:
            reservation = idempotency_store.reserve(idempotency_key, body, request_id)
        except IdempotencyConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if reservation["action"] == "replay":
            _audit_replay(request_id, idempotency_key)
            response = dict(reservation["response"])
            response["idempotency_replayed"] = True
            return response
        if reservation["action"] == "in_progress":
            raise HTTPException(
                status_code=409,
                detail="A request with this Idempotency-Key is already in progress",
            )

    try:
        response = routing_manager.route(body, request_id=request_id)
    except RoutingContractError as exc:
        if idempotency_key:
            idempotency_store.fail(idempotency_key)
        raise HTTPException(status_code=502, detail={"message": str(exc), "attempts": exc.attempts}) from exc
    except RoutingUnavailable as exc:
        if idempotency_key:
            idempotency_store.fail(idempotency_key)
        raise HTTPException(
            status_code=503,
            detail={"message": str(exc), "attempts": exc.attempts},
        ) from exc
    except Exception:
        if idempotency_key:
            idempotency_store.fail(idempotency_key)
        raise

    response["idempotency_replayed"] = False
    if idempotency_key:
        idempotency_store.complete(idempotency_key, response)
    return response


@router.get("/status")
def routing_status():
    return routing_manager.status()


@router.get("/events")
def routing_events(limit: int = Query(default=50, ge=1, le=200)):
    events = audit_store.list_events(limit=min(limit * 4, 800))
    routing_types = {"routing_success", "routing_failure", "routing_idempotency_replay", "routing_comparison"}
    filtered = [event for event in events if event["event_type"] in routing_types]
    return {"events": filtered[:limit], "count": min(len(filtered), limit)}

@router.post("/compare")
def compare_models(request: Request, payload: PredictionInput):
    """Diagnostic comparison: run one input through both model services."""
    request_id = getattr(request.state, "request_id", None)
    return routing_manager.compare(payload.model_dump(), request_id=request_id)
