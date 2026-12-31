# Kubernetes deployment templates

These manifests are optional deployment templates. They are not a live deployment.

Before applying, publish a versioned container image, set the image owner/tag, provision the `model-artifacts` and `routing-state` PVCs, and copy the independently trained files (`random_forest.joblib`, `xgboost.joblib`, `thresholds.json`) into the model-artifacts volume. Ensure the model-service containers mount that volume at `/app/models/artifacts`.

Apply the namespace, PVCs, ConfigMap, model services and gateway in that order. Keep the gateway at one replica: the supplied circuit-breaker state is process-local. Add network policies, ingress security, storage classes and resource sizing for the target cluster. Prometheus, Grafana and Streamlit are not deployed by these manifests.
