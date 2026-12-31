# Model Routing & Resilience

A standalone inference gateway that routes requests between two independently running model services, selects an eligible service using health and in-flight utilization, and preserves service when one model becomes unhealthy or overloaded.

## Core capabilities

- Health-aware, least-loaded request routing (primary wins equal-load ties).
- Independent Random Forest primary and XGBoost fallback model services.
- Bounded retries, request timeouts and per-service capacity limits.
- Circuit breaker with closed, open and half-open recovery states.
- Idempotency keys and append-only routing audit events.
- Diagnostic side-by-side model comparison using identical inputs.
- Prometheus metrics, Grafana dashboards and a Streamlit operations interface.

## Architecture

```text
Client / Streamlit
       |
       v
FastAPI routing gateway
       |
       v
Health-aware ModelRouter
   /                  \nRandom Forest       XGBoost
Primary service     Fallback service
   \                  /
       routed response
              |
     SQLite audit + idempotency
              |
      Prometheus -> Grafana
```

## Data and model training

The independent training package uses the AI4I 2020 Predictive Maintenance Dataset from the UCI Machine Learning Repository (dataset 601). It trains on machine type, air temperature, process temperature, rotational speed, torque and tool wear; `Machine failure` is the target. Identifier and failure-mode columns are not used as predictors.

Create/activate the virtual environment and install development dependencies:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

Set a strong `GRAFANA_ADMIN_PASSWORD` in `.env`, then train the models:

```bash
python -m model_pipeline.train
```

Add `--refresh-data` to download a new dataset copy. The pipeline validates the data, creates stratified 60/20/20 train/calibration/test partitions, chooses decision thresholds using calibration data only, and reports final metrics on the untouched test split. It writes: `models/artifacts/random_forest.joblib`, `models/artifacts/xgboost.joblib`, `models/artifacts/thresholds.json` and `models/artifacts/manifest.json`. Binary models and dataset files remain local; thresholds and manifest are reviewable metadata.

## Start services

```bash
python scripts/model_routing_preflight.py
LOCAL_UID=$(id -u) LOCAL_GID=$(id -g) docker compose up -d --build
docker compose ps
```

Run the Streamlit dashboard separately:

```bash
streamlit run frontend/streamlit_app/app.py --server.address 127.0.0.1 --server.port 8502
```

## Local URLs

| Component | URL |
|---|---|
| Streamlit dashboard | http://localhost:8502 |
| FastAPI Swagger | http://localhost:8011/docs |
| Routing status | http://localhost:8011/routing/status |
| Routing audit events | http://localhost:8011/routing/events |
| Prometheus | http://localhost:9094 |
| Grafana | http://localhost:3003 |

## API examples

Normal routing: `POST /routing/predict`

Diagnostic model comparison: `POST /routing/compare`

Service status: `GET /routing/status`

Audit history: `GET /routing/events`

Use the same validated input for `/routing/predict` and `/routing/compare`. The normal route chooses a service using the configured policy; comparison invokes both eligible services diagnostically and does not modify circuit-breaker state.

## Tests and load checks

```bash
python -m pytest backend/tests model_pipeline/tests frontend/streamlit_app/tests -q
locust -f routing_locustfile.py --host http://localhost:8011
```

Start with a small Locust user count. Establish performance objectives from a representative workload rather than extrapolating production capacity from a short local baseline.

## Operational boundaries

The supplied circuit-breaker state is local to one gateway process; use one gateway replica unless shared state or service-mesh coordination is added. Kubernetes manifests are deployment templates and require a cluster, storage provisioning, model artifacts and network policies. The GHCR workflow publishes a container image on version tags; it does not deploy a live cluster automatically.
