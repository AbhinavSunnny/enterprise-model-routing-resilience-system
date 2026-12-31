# Project 10 Kubernetes deployment bundle

These manifests are optional. Docker Compose is the primary local deployment path; Kubernetes is not required for the initial local implementation.

## Before applying

1. Publish an image by pushing a `v*` tag, or build and push your own image.
2. Replace `REPLACE_WITH_GITHUB_OWNER` and `REPLACE_WITH_TAG` in all three Deployment manifests.
3. Provision the `model-artifacts` PVC and copy `random_forest.joblib` and `xgboost.joblib` into the mounted directory. The threshold file is already included in the container image at `/app/ml/evaluation/thresholds.json`.
4. Provision the `routing-state` PVC with a ReadWriteOnce block-storage class. It persists the gateway's SQLite idempotency ledger across pod restarts. Set `storageClassName` in the PVC manifests to a class supported by your cluster.
5. The API pod declares `fsGroup: 10001` so the non-root container user can write to the mounted routing-state volume; verify this behaviour with your storage driver.
6. Review resource requests/limits, network policies and ingress/security settings for your cluster.

## Apply

```bash
kubectl apply -f namespace.yaml
kubectl apply -f model-artifacts-pvc.yaml -f routing-state-pvc.yaml
# Populate the model-artifacts PVC before starting the model-service deployments.
kubectl apply -f configmap.yaml
kubectl apply -f model-primary-deployment.yaml -f model-primary-service.yaml
kubectl apply -f model-fallback-deployment.yaml -f model-fallback-service.yaml
kubectl apply -f api-deployment.yaml -f api-service.yaml
```

The circuit-breaker state is local to the gateway process. Keep the API at one replica for the supplied verified behaviour. Multiple gateway replicas need shared circuit-state/control-plane coordination before claiming globally coordinated routing. These manifests do not deploy Prometheus, Grafana or Streamlit; use the supplied Docker Compose stack for the complete local observability setup or add cluster-native monitoring for a cluster deployment.
