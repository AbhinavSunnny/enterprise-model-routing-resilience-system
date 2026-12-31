# Project 10 — Enterprise Model Routing Resilience System

## Project objective

Build an enterprise AI routing gateway that keeps supported inference requests available across independently running model services through health-aware routing, bounded retries, circuit breakers, fallback, recovery and traceable operations.

## Inherited from Project 09

- AI4I feature schema and previously trained Random Forest/XGBoost artifacts.
- FastAPI application and original `/predict` path.
- Existing model release registry, canary and rollback endpoints.
- SQLite audit ledger, prediction logging and request correlation middleware.
- Prometheus/Grafana conventions, Streamlit interface, Docker and Python test stack.

## Added for Project 10

- Independent Random Forest primary model-service process.
- Independent XGBoost fallback model-service process.
- Health- and load-aware gateway routing at `/routing/predict`.
- Per-service in-flight capacity limits and load-shedding signals.
- Per-service circuit breaker with half-open recovery.
- Configurable retries and timeouts.
- Persistent Idempotency-Key store for request de-duplication and response replay.
- Routing status and audit endpoints.
- Prometheus routing metrics and alert rules.
- Grafana routing dashboard and Streamlit routing view.
- Locust gateway workload.
- CI test + Compose validation + container build; tag-driven GHCR image publishing.
- Optional Kubernetes Deployment/Service manifests.

## Proposed acceptance targets

- Workflow completion: at least 90% on the agreed representative test set.
- Correctness: at least 90% on reviewed supported test cases.
- Critical traceability: 100%.
- Manual effort reduction: target at least 25%, measured against a documented manual baseline.
- Reliability: p95 latency, successful run rate, failure/retry rate and recovery time measured under representative load; final SLO thresholds must be baselined before release.

## Acceptance evidence to collect

- [ ] Existing Project 09 tests still pass.
- [ ] New Project 10 unit tests pass.
- [ ] `/routing/predict` selects primary while healthy.
- [ ] Stopping primary routes requests to fallback.
- [ ] Circuit breaker opens after configured failures.
- [ ] Recovered primary is validated by a half-open request.
- [ ] Idempotent retries replay completed responses without duplicate inference execution.
- [ ] Same idempotency key with a changed body is rejected with HTTP 409.
- [ ] Routing audit records are traceable by request ID.
- [ ] Prometheus scrapes API, primary and fallback services.
- [ ] Grafana and Streamlit routing views show operational state.
- [ ] CI workflow passes; image build succeeds.
- [ ] Locust results are recorded with representative throughput, error rate and p95 latency.
- [ ] Manual workflow baseline and automated workflow time are measured before claiming time savings.

## Known limitation

Circuit-breaker state is process-local. Keep one gateway replica until shared state or a service mesh is implemented and validated. The Kubernetes manifests are optional and require model artifact storage to be provisioned before deployment.

## No premature completion claim

Do not mark Project 10 complete based only on code generation or unit tests. Completion requires the end-to-end failover/recovery exercise and measured load evidence in the target environment.

## Implementation verification checklist

- [ ] Primary and fallback run as separate containers/processes.
- [ ] `/routing/predict` serves through the primary under normal conditions.
- [ ] Health probes detect an unavailable primary.
- [ ] Gateway redirects requests to the fallback and records a reason.
- [ ] Circuit breaker opens after the configured repeated failures.
- [ ] Half-open recovery allows one probe and closes after a successful request.
- [ ] Overload/load-shedding and bounded retry behaviour are demonstrated.
- [ ] Routing outcomes are retained in audit history by request ID.
- [ ] Prometheus scrapes the gateway and both model services.
- [ ] Grafana routing dashboard and Streamlit Routing Resilience page work.
- [ ] CI tests, Compose validation and image build pass.
- [ ] Version-tag workflow publishes to GHCR when intentionally triggered.
- [ ] Locust records throughput, error rate and p95 under representative load.
- [ ] Optional Kubernetes manifests are adapted, validated and deployed only in a configured cluster.
