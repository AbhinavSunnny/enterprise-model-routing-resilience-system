# Project 10 — Enterprise Model Routing Resilience System

## Goal

Provide a gateway that sends a validated AI inference request to an independently running primary model service, detects service health and request failures, and routes to an independently running fallback model service when appropriate.

## Reused from Project 09

- FastAPI application, request correlation middleware and original `/predict` endpoint.
- AI4I feature schema, preprocessing helper, trained Random Forest and XGBoost artifacts, and calibrated thresholds.
- Existing prediction/audit SQLite store and append-only event API.
- Prometheus client and `/metrics` endpoint.
- Grafana and Prometheus provisioning conventions.
- Docker image build, Docker Compose, Streamlit shell and release lifecycle.
- Pytest and Locust foundations.

## New Project 10 runtime path

`Client -> FastAPI gateway -> health-aware ModelRouter -> primary model service -> fallback model service`

The gateway probes `/internal/health`, reads each service’s in-flight count/capacity, chooses the least-loaded healthy service (primary wins ties), invokes `/internal/predict`, measures latency and errors, and maintains a circuit breaker per service. A service enforces a configurable in-flight ceiling and returns HTTP 429 under load so the gateway can shed work to the other healthy service. A closed circuit permits normal traffic; an open circuit skips that service; after the recovery cooldown, one half-open request is allowed to test recovery. A successful request closes the circuit.

The primary model service loads `random_forest.joblib`; the fallback service loads `xgboost.joblib`. Both use the existing `ml/evaluation/thresholds.json` and feature-building code. The independent services run as separate containers/processes, not merely as aliases inside one Python process.

## API

- `POST /routing/predict` — new routed inference endpoint.
- `GET /routing/status` — current cached health, circuit state and recovery timer for both model services.
- `GET /routing/events` — routing success/failure and replay events from the existing audit ledger.
- Optional `Idempotency-Key` header on `POST /routing/predict` — replays a completed response for the same key/body, rejects a key reused with a different body, and prevents concurrent duplicate execution.
- `GET /metrics` — existing Project 09 metrics plus Project 10 routing and model-service metrics.
- `POST /predict` — Project 09 legacy route remains available for comparison.
- `/releases/*` — Project 09 release management remains available.

## Data sources

- AI4I 2020: representative machine feature records to generate inference inputs. It is not a routing telemetry source.
- Prometheus: live operational telemetry scraped from the gateway and both model-service containers. GitHub Actions is CI/CD automation, not a primary data source.

## Failure exercise

1. Start the Compose stack and confirm both services are healthy.
2. Send requests to `/routing/predict` and confirm `selected_service=primary`.
3. Stop the primary container: `docker compose stop model-primary`.
4. Send a request again. The gateway health check should fail and the fallback model should serve it; response includes `fallback_used=true` and a fallback reason.
5. Start the primary again: `docker compose start model-primary`.
6. Wait for the health cache/circuit recovery interval. A permitted half-open request validates the primary; successful inference closes the circuit.
7. Inspect `/routing/status`, `/routing/events`, Prometheus and Grafana.

## Operational boundaries

- Circuit state is process-local. Run one gateway replica for this implementation; a multi-replica production gateway needs shared state or service-mesh coordination.
- The gateway validates the incoming feature schema with Pydantic before routing.
- A malformed upstream response is surfaced as an error rather than silently hidden by fallback.
- The routing API does not imply business approval for consequential downstream actions; it only routes inference requests and records evidence.
- p95/SLO thresholds are provisional alert thresholds and must be baselined under the agreed workload.
