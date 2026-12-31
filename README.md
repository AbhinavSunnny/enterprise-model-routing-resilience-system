# Project 10 — Enterprise Model Routing Resilience System

MLOps & AI Infrastructure Engineering | Difficulty: High / Hard

## 1. Purpose

This project builds an enterprise AI inference gateway that routes validated requests between independently running model services. It checks service health and in-flight utilization, selects the least-loaded healthy service (primary wins ties), applies bounded retry/timeout policies, isolates repeated failures with circuit breakers, sheds work to the alternate service under pressure, and records decisions for operational review.

Project 09's model-release lifecycle remains available, but Project 10's new runtime path is `POST /routing/predict`.

## 2. Problem addressed

An AI service can become slow, unhealthy, overloaded or unavailable while business applications continue sending requests. Project 10 aims to keep the supported inference workflow available by detecting service failures, selecting a healthy alternative, measuring the result and retaining traceable evidence.

## 3. Data sources

### AI4I 2020 Predictive Maintenance Dataset

The trained Project 09 model artifacts consume six features: machine type, air temperature, process temperature, rotational speed, torque and tool wear. AI4I is the representative model input source used to train and test inference services; it does not provide routing telemetry.

### Prometheus

Prometheus scrapes live metrics from the gateway, primary model service and fallback model service. It supplies operational time-series telemetry for service health, routing/fallback counts, circuit state, errors and latency.

GitHub Actions is CI/CD automation, not a primary data source.

## 4. Runtime architecture

```text
Enterprise client
      |
      v
FastAPI gateway
      |
      v
Health-aware ModelRouter
  | circuit breaker + bounded retry + timeout + audit + idempotency
  +-----------------------------+
  |                             |
  v                             v
Primary model service       Fallback model service
Random Forest               XGBoost
  |                             |
  +-------------+---------------+
                |
         Routed response
                |
       SQLite audit/idempotency
                |
     Prometheus -> Grafana
     Streamlit operations view
```

The two model services are separate container processes and load separate artifacts. The gateway does not call the legacy in-process RF/XGB failover path for `/routing/predict`.

## 5. Main capabilities

- Health- and load-aware model routing using per-service in-flight utilization.
- Separate model-service processes and health endpoints.
- Per-service in-flight capacity limits/load shedding and circuit breaker: closed, open and half-open states.
- Bounded retries and request timeouts.
- Controlled fallback and recovery path.
- Optional `Idempotency-Key` request de-duplication with persistent response replay.
- Append-only routing audit records.
- Prometheus metrics, alert rules and a Grafana routing dashboard.
- Streamlit Routing Resilience page.
- Docker Compose deployment, Kubernetes manifests and Locust load workload.
- GitHub Actions CI test/build workflow and tag-based GHCR image publishing.
- Existing Project 09 prediction, model registry and release-management features retained.

## 6. Technology stack

| Layer | Technology |
|---|---|
| Language | Python 3.11 |
| Gateway/model API | FastAPI, HTTPX |
| ML inference | scikit-learn Random Forest, XGBoost |
| Model input source | AI4I 2020 |
| Operational telemetry | Prometheus |
| Dashboard | Grafana + Streamlit |
| Persistence | SQLite audit and idempotency ledger; existing MLflow tracking |
| Containers | Docker, Docker Compose |
| Orchestration | Kubernetes manifests |
| CI/CD | GitHub Actions; GHCR image publication on version tags |
| Testing/load | Pytest, Locust |

## 7. Repository additions

- `backend/app/routing/` — gateway router, circuit breaker, idempotency store, internal model-service app, metrics and API.
- `backend/tests/test_project10_*.py` — circuit, gateway and idempotency tests.
- `frontend/streamlit_app/routing_view.py` — routing operations page.
- `routing_locustfile.py` — load workload for `/routing/predict`.
- `infrastructure/prometheus/alerts/project10-routing.yml` — routing alerts.
- `infrastructure/grafana/dashboards/project10-routing.json` — routing dashboard.
- `deployment/kubernetes/` — optional service/deployment manifests.
- `docs/PROJECT10_ARCHITECTURE.md` and `docs/PROJECT10_RUNBOOK.md` — design and operations.

## 8. Prerequisites and model artifacts

Python 3.11 and Docker Desktop are recommended for local use. The existing Project 09 artifacts must be present:

```text
ml/artifacts/random_forest.joblib
ml/artifacts/xgboost.joblib
ml/evaluation/thresholds.json
```

This pack deliberately reuses the existing trained artifacts; it does not retrain or alter them. If those files are missing, restore them using the Project 09 model preparation/training/export process before starting containers.

## 9. Local setup and launch

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
cp .env.example .env
```

Set a strong `GRAFANA_ADMIN_PASSWORD`. Leave `RELEASE_CONTROL_TOKEN` empty unless you deliberately enable the inherited Project 09 release mutation endpoints.

Check artifacts and compose configuration:

```bash
python scripts/project10_preflight.py
docker compose config --quiet
```

Start all services:

```bash
LOCAL_UID=$(id -u) LOCAL_GID=$(id -g) docker compose up -d --build
docker compose ps
```

The API container matches the host UID/GID for writable SQLite and MLflow bind mounts.

## 10. Endpoints

| Component | URL |
|---|---|
| Gateway/API | http://localhost:8001 |
| Swagger API docs | http://localhost:8001/docs |
| Readiness | http://localhost:8001/ready |
| Routing status | http://localhost:8001/routing/status |
| Routing audit events | http://localhost:8001/routing/events |
| Prometheus | http://localhost:9092 |
| Grafana | http://localhost:3002 |
| Streamlit | http://localhost:8502 |

Run Streamlit separately:

```bash
streamlit run frontend/streamlit_app/app.py --server.address 127.0.0.1 --server.port 8502
```

## 11. Test routing

```bash
curl -sS -X POST http://localhost:8001/routing/predict \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-request-0001' \
  -d '{"type":"L","air_temperature":300,"process_temperature":310,"rotational_speed":1500,"torque":40,"tool_wear":10}'
```

A first request should normally show `selected_service: "primary"`. Repeating the same request with the same key and body should return the stored result with `idempotency_replayed: true`. Reusing that key with a different body returns HTTP 409.

## 12. Controlled failure and recovery exercise

```bash
docker compose stop model-primary
# Wait for the short health cache to expire, then send the routed request again.
curl -sS -X POST http://localhost:8001/routing/predict \
  -H 'Content-Type: application/json' \
  -d '{"type":"L","air_temperature":300,"process_temperature":310,"rotational_speed":1500,"torque":40,"tool_wear":10}'
docker compose start model-primary
```

Expected evidence: the response is served by `fallback`, includes `fallback_used: true` and a failure reason, and the event appears in `/routing/events`. After the configured circuit recovery window, a half-open attempt can verify the recovered primary and close its circuit.

Detailed commands and expected outputs are in `docs/PROJECT10_RUNBOOK.md`.

## 13. CI/CD

- Pull requests and pushes to `main`/`develop` run the existing backend, ML and Streamlit test suites, validate Docker Compose configuration and build the service image.
- Pushing a version tag such as `v1.0.0` builds and publishes the container image to GitHub Container Registry (GHCR).
- The GHCR workflow publishes an image; it does not deploy automatically to a live cluster. Kubernetes deployment remains an intentional operator action using `deployment/kubernetes/`.

## 14. Tests and load testing

```bash
python -m pytest backend/tests ml/tests frontend/streamlit_app/tests -q
locust -f routing_locustfile.py --host http://localhost:8001
```

Use a small Locust user count first. Record success rate, fallback rate and p95 latency under a representative workload before setting final SLO thresholds.

## 15. Proposed measurable acceptance targets

- Workflow completion: at least 90% on the agreed representative routing test set.
- Output correctness: at least 90% on reviewed supported AI4I test cases.
- Critical traceability: 100% of critical routing results linked to request ID, selected service and routing evidence.
- Operational efficiency: measure manual baseline versus the routed workflow; target at least 25% less manual workflow time.
- Reliability/performance: record successful request rate, fallback rate, error/retry rate and p95 latency under the agreed Locust workload; establish final SLO thresholds from the measured baseline before release.
- Recovery: verify primary outage, fallback, primary recovery and half-open circuit transition without losing or duplicating an idempotent request.

These are acceptance targets to test, not pre-measured results.

## 16. Operational limits and security

- The circuit-breaker state is local to one gateway process. The supplied Kubernetes API Deployment uses one replica. A multi-replica gateway needs shared circuit state or service-mesh coordination.
- Internal model-service ports are not published to the host in Docker Compose; only the gateway is exposed. In Kubernetes, restrict internal service access with network policies before production use.
- Idempotency records persist in `ml/prediction_log/routing_requests.db`; the Docker Compose host volume keeps them across container restarts.
- The gateway records request IDs, selected service, fallback reason, attempts and latency. It does not log raw sensor values into routing audit events.
- Never commit `.env`, tokens, API keys, databases or model binaries. Rotate credentials if an actual secret was included in a shared archive.
- A successful container start is not sufficient for project acceptance. Complete the primary-down/fallback/recovery exercise and collect load-test evidence.
