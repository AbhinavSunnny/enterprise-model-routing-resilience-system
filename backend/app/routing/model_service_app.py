"""Independent HTTP model-service process used by the Project 10 gateway."""
from __future__ import annotations

import json
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import joblib
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest

from app.core.config import settings
from app.routing.metrics import MODEL_SERVICE_LATENCY, MODEL_SERVICE_REQUESTS
from app.schemas import PredictionInput
from app.services.model_service import build_features

logger = logging.getLogger(__name__)
_active_lock = threading.Lock()
_active_requests = 0
MODEL_SERVICE_ACTIVE_REQUESTS = Gauge(
    "emrs_model_service_active_requests",
    "Current in-flight inference requests in this model-service process.",
    ["model_name"],
)


def _load_runtime():
    model_path = Path(settings.ROUTING_MODEL_PATH)
    if not model_path.is_file():
        raise FileNotFoundError(f"Model artifact does not exist: {model_path}")
    with model_path.open("rb") as file:
        model = joblib.load(file)
    with Path(settings.THRESHOLDS_PATH).open(encoding="utf-8") as file:
        thresholds = json.load(file)
    threshold_key = settings.ROUTING_MODEL_THRESHOLD_KEY
    if threshold_key not in thresholds:
        raise KeyError(f"Threshold key {threshold_key!r} not found in {settings.THRESHOLDS_PATH}")
    threshold = float(thresholds[threshold_key]["selected_threshold"])
    return model, threshold


@asynccontextmanager
async def lifespan(app: FastAPI):
    model, threshold = _load_runtime()
    app.state.model = model
    app.state.threshold = threshold
    app.state.model_loaded = True
    logger.info(
        "Model service started | model=%s | artifact=%s | threshold=%.4f | max_in_flight=%s",
        settings.ROUTING_MODEL_NAME,
        settings.ROUTING_MODEL_PATH,
        threshold,
        settings.ROUTING_MODEL_MAX_IN_FLIGHT,
    )
    yield
    app.state.model_loaded = False


app = FastAPI(
    title=f"{settings.ROUTING_MODEL_NAME} Model Service",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/internal/health")
def internal_health():
    loaded = bool(getattr(app.state, "model_loaded", False))
    with _active_lock:
        active = _active_requests
    capacity = settings.ROUTING_MODEL_MAX_IN_FLIGHT
    MODEL_SERVICE_ACTIVE_REQUESTS.labels(model_name=settings.ROUTING_MODEL_NAME).set(active)
    return {
        "status": "healthy" if loaded else "unhealthy",
        "model_loaded": loaded,
        "model_name": settings.ROUTING_MODEL_NAME,
        "active_requests": active,
        "max_concurrency": capacity,
        "utilization": round(min(1.0, active / max(1, capacity)), 3),
    }


@app.post("/internal/predict")
def internal_predict(payload: PredictionInput):
    global _active_requests
    if not getattr(app.state, "model_loaded", False):
        raise HTTPException(status_code=503, detail="Model service is not ready")

    with _active_lock:
        if _active_requests >= settings.ROUTING_MODEL_MAX_IN_FLIGHT:
            MODEL_SERVICE_REQUESTS.labels(
                model_name=settings.ROUTING_MODEL_NAME, outcome="overloaded"
            ).inc()
            raise HTTPException(status_code=429, detail="Model service is at its in-flight request limit")
        _active_requests += 1
        MODEL_SERVICE_ACTIVE_REQUESTS.labels(model_name=settings.ROUTING_MODEL_NAME).set(_active_requests)

    started = time.perf_counter()
    try:
        features = build_features(payload)
        probability = float(app.state.model.predict_proba(features)[0][1])
        prediction = int(probability >= app.state.threshold)
        elapsed = time.perf_counter() - started
        MODEL_SERVICE_REQUESTS.labels(
            model_name=settings.ROUTING_MODEL_NAME, outcome="success"
        ).inc()
        MODEL_SERVICE_LATENCY.labels(
            model_name=settings.ROUTING_MODEL_NAME
        ).observe(elapsed)
        return {
            "probability": round(probability, 6),
            "prediction": prediction,
            "prediction_label": "Failure" if prediction == 1 else "Normal",
            "model_name": settings.ROUTING_MODEL_NAME,
            "threshold": app.state.threshold,
            "inference_latency_ms": round(elapsed * 1000, 3),
        }
    except Exception as exc:
        MODEL_SERVICE_REQUESTS.labels(
            model_name=settings.ROUTING_MODEL_NAME, outcome="error"
        ).inc()
        logger.exception("Inference failed in model service %s", settings.ROUTING_MODEL_NAME)
        raise HTTPException(status_code=500, detail="Model inference failed") from exc
    finally:
        with _active_lock:
            _active_requests = max(0, _active_requests - 1)
            MODEL_SERVICE_ACTIVE_REQUESTS.labels(model_name=settings.ROUTING_MODEL_NAME).set(_active_requests)


@app.get("/metrics")
def model_metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
