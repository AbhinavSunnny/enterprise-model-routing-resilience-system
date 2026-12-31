# Project 10 Operations Runbook

## Start locally

```bash
cp .env.example .env
# Set a strong GRAFANA_ADMIN_PASSWORD and any required RELEASE_CONTROL_TOKEN.
# Confirm model artifacts and threshold file exist before starting.
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

Required files from the Project 09 model preparation:

- `ml/artifacts/random_forest.joblib`
- `ml/artifacts/xgboost.joblib`
- `ml/evaluation/thresholds.json`

## Health and test

```bash
curl -s http://localhost:8001/health
curl -s http://localhost:8001/routing/status
curl -s http://localhost:8001/docs
```

Example routed request:

```bash
curl -sS -X POST http://localhost:8001/routing/predict \
  -H 'Content-Type: application/json' \
  -d '{"type":"L","air_temperature":300,"process_temperature":310,"rotational_speed":1500,"torque":40,"tool_wear":10}'
```

## Duplicate-request protection

Clients that may retry requests should send a stable `Idempotency-Key` header. A completed duplicate returns the cached result with `idempotency_replayed: true`; reusing the same key with a different body returns HTTP 409. An in-progress duplicate also returns HTTP 409. Failed or interrupted work can be retried after the persisted in-progress lease expires (default 120 seconds). The store is persisted under `ml/prediction_log/routing_requests.db`.

## Controlled failover exercise

```bash
docker compose stop model-primary
# Allow the 3-second health cache to expire if a previous probe was cached.
curl -sS -X POST http://localhost:8001/routing/predict \
  -H 'Content-Type: application/json' \
  -d '{"type":"L","air_temperature":300,"process_temperature":310,"rotational_speed":1500,"torque":40,"tool_wear":10}'

docker compose logs --tail=100 api model-primary model-fallback
docker compose start model-primary
```

A successful failover response should include `selected_service: "fallback"`, `fallback_used: true`, and a `fallback_reason`. This proves the runtime gateway path; it is distinct from Project 09's model-release rollback.

## Monitoring

- Prometheus: http://localhost:9092
- Grafana: http://localhost:3002
- Streamlit: http://localhost:8502
- API docs: http://localhost:8001/docs

Key metrics:

- `emrs_routing_requests_total`
- `emrs_routing_fallbacks_total`
- `emrs_routing_service_errors_total`
- `emrs_routing_latency_seconds`
- `emrs_routing_service_health`
- `emrs_routing_circuit_state`
- `emrs_model_service_requests_total`
- `emrs_model_service_inference_latency_seconds`

## Tests and load test

```bash
python -m pytest backend/tests ml/tests frontend/streamlit_app/tests -q
locust -f routing_locustfile.py --host http://localhost:8001
```

Start with a low user count and ramp gradually. Record baseline and p95 before selecting SLO thresholds.

## Stop

```bash
docker compose down
```

To remove monitoring volumes too, use `docker compose down -v` only when you intentionally want to delete retained Prometheus/Grafana history.
