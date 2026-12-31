# Independent model training pipeline

The platform owns its training process and model artifacts. The pipeline has no dependency on a model registry, release manager, canary workflow or experiment-tracking service.

## Dataset and features

The pipeline downloads AI4I 2020 from UCI dataset 601. It trains on machine type, air temperature, process temperature, rotational speed, torque and tool wear. `Machine failure` is the binary target. Identifier fields and failure-mode columns are excluded from predictor inputs to avoid leakage.

## Reproduce model artifacts

From the repository root, in the project virtual environment:

```bash
python -m model_pipeline.train
```

Use `--refresh-data` to download a fresh dataset copy. The script validates required columns, data types, ranges and target classes; splits the data into stratified 60/20/20 train/calibration/test partitions; trains Random Forest and XGBoost; chooses decision thresholds on calibration data only; and calculates final metrics on the untouched test partition.

## Generated outputs

- `models/artifacts/random_forest.joblib`
- `models/artifacts/xgboost.joblib`
- `models/artifacts/thresholds.json`
- `models/artifacts/manifest.json`
- `data/raw/ai4i2020.csv`
- `data/processed/train.csv`, `calibration.csv`, `test.csv`

Dataset files and model binaries are local outputs excluded from Git. Thresholds and the manifest are reviewable metadata. The manifest records the dataset hash, training timestamp, split sizes, model hashes, thresholds and held-out test metrics.

## Validate and run

```bash
python scripts/model_routing_preflight.py
LOCAL_UID=$(id -u) LOCAL_GID=$(id -g) docker compose up -d --build
```

Both model services mount `models/artifacts/` read-only and independently load their own model and threshold.
