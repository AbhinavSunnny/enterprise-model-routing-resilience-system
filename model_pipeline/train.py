"""Train and validate independent primary/fallback models from AI4I 2020.

Run from the repository root:
    python -m model_pipeline.train

Use --refresh-data to download a fresh copy of the UCI dataset before training.

The workflow uses separate train/calibration/test partitions. Decision
thresholds are selected only on the calibration partition; final metrics are
reported only on the untouched test partition.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBClassifier

from model_pipeline.schema import (
    CATEGORICAL_FEATURES,
    FEATURE_COLUMNS,
    FEATURE_BOUNDS,
    NUMERIC_FEATURES,
    TARGET_COLUMN,
    VALID_MACHINE_TYPES,
)

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
ARTIFACT_DIR = ROOT / "models" / "artifacts"
DATASET_PATH = RAW_DIR / "ai4i2020.csv"
RANDOM_STATE = 42
TEST_SIZE = 0.20
CALIBRATION_SIZE_OF_REMAINDER = 0.25  # yields 60/20/20 train/calibration/test
PRECISION_FLOOR = 0.50
THRESHOLD_CANDIDATES = [round(float(x), 2) for x in np.arange(0.05, 0.96, 0.05)]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_dataset(refresh: bool = False) -> Path:
    """Download AI4I 2020 from the UCI repository when no local copy exists."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if DATASET_PATH.is_file() and not refresh:
        print(f"Using existing dataset: {DATASET_PATH}")
        return DATASET_PATH

    try:
        from ucimlrepo import fetch_ucirepo
    except ImportError as exc:  # pragma: no cover - installation hint
        raise RuntimeError(
            "ucimlrepo is required. Install development requirements with "
            "`pip install -r requirements-dev.txt`."
        ) from exc

    print("Downloading AI4I 2020 from the UCI Machine Learning Repository (dataset 601)...")
    dataset = fetch_ucirepo(id=601)
    features = dataset.data.features
    targets = dataset.data.targets
    frame = pd.concat([features, targets], axis=1)
    if TARGET_COLUMN not in frame.columns:
        raise ValueError(
            f"UCI dataset response does not contain target column {TARGET_COLUMN!r}; "
            f"received columns: {list(frame.columns)}"
        )
    temporary = DATASET_PATH.with_suffix(".csv.tmp")
    frame.to_csv(temporary, index=False)
    temporary.replace(DATASET_PATH)
    print(f"Downloaded {len(frame):,} rows and {len(frame.columns)} columns.")
    return DATASET_PATH


def validate_dataset(frame: pd.DataFrame) -> pd.DataFrame:
    """Validate required AI4I features and target; reject unsafe training data."""
    required = FEATURE_COLUMNS + [TARGET_COLUMN]
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(f"AI4I dataset is missing required columns: {missing}")

    selected = frame[required].copy()
    if selected.isna().any().any():
        missing_counts = selected.isna().sum()
        raise ValueError(
            "AI4I training columns contain missing values: "
            f"{missing_counts[missing_counts > 0].to_dict()}"
        )

    invalid_types = set(selected["Type"].astype(str).unique()) - VALID_MACHINE_TYPES
    if invalid_types:
        raise ValueError(f"Unexpected machine types: {sorted(invalid_types)}")

    for column in NUMERIC_FEATURES + [TARGET_COLUMN]:
        selected[column] = pd.to_numeric(selected[column], errors="raise")
        if not np.isfinite(selected[column].to_numpy(dtype=float)).all():
            raise ValueError(f"Column {column!r} contains non-finite values")

    if not set(selected[TARGET_COLUMN].unique()).issubset({0, 1}):
        raise ValueError(f"{TARGET_COLUMN!r} must contain only binary labels 0 and 1")
    if selected[TARGET_COLUMN].nunique() != 2:
        raise ValueError("Training data must contain both machine-failure classes")

    for column, (minimum, maximum) in FEATURE_BOUNDS.items():
        outside = (selected[column] < minimum) | (selected[column] > maximum)
        if outside.any():
            raise ValueError(
                f"{column!r} has {int(outside.sum())} values outside "
                f"the accepted range [{minimum}, {maximum}]"
            )

    if selected.duplicated().any():
        # AI4I can contain repeated feature combinations; do not silently drop
        # records because they may be legitimate observations.
        print(f"Note: {int(selected.duplicated().sum())} repeated feature/target rows found; retained.")
    return selected


def split_dataset(frame: pd.DataFrame) -> tuple[pd.DataFrame, ...]:
    """Create reproducible, stratified 60/20/20 train/calibration/test sets."""
    X = frame[FEATURE_COLUMNS]
    y = frame[TARGET_COLUMN].astype(int)
    X_train_cal, X_test, y_train_cal, y_test = train_test_split(
        X,
        y,
        test_size=TEST_SIZE,
        random_state=RANDOM_STATE,
        stratify=y,
    )
    X_train, X_cal, y_train, y_cal = train_test_split(
        X_train_cal,
        y_train_cal,
        test_size=CALIBRATION_SIZE_OF_REMAINDER,
        random_state=RANDOM_STATE,
        stratify=y_train_cal,
    )
    return X_train, X_cal, X_test, y_train, y_cal, y_test


def build_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore"),
                CATEGORICAL_FEATURES,
            ),
            ("numeric", "passthrough", NUMERIC_FEATURES),
        ],
        remainder="drop",
    )


def select_threshold(
    y_true: pd.Series | np.ndarray,
    probabilities: np.ndarray,
    precision_floor: float = PRECISION_FLOOR,
) -> dict[str, float]:
    """Prioritize recall while requiring a minimum calibration precision."""
    y = np.asarray(y_true, dtype=int)
    p = np.asarray(probabilities, dtype=float)
    if len(y) != len(p) or len(y) == 0:
        raise ValueError("y_true and probabilities must have the same non-zero length")
    if not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
        raise ValueError("probabilities must be finite values between 0 and 1")

    evaluated = []
    for threshold in THRESHOLD_CANDIDATES:
        predicted = (p >= threshold).astype(int)
        evaluated.append({
            "threshold": float(threshold),
            "precision": float(precision_score(y, predicted, zero_division=0)),
            "recall": float(recall_score(y, predicted, zero_division=0)),
            "f1_score": float(f1_score(y, predicted, zero_division=0)),
        })

    eligible = [item for item in evaluated if item["precision"] >= precision_floor]
    if eligible:
        selected = max(eligible, key=lambda item: (item["recall"], item["f1_score"]))
        selection_rule = f"maximum recall subject to precision >= {precision_floor:.2f}"
    else:
        selected = max(evaluated, key=lambda item: item["f1_score"])
        selection_rule = "maximum F1 because no threshold met the precision floor"

    return {
        **{key: round(float(value), 6) for key, value in selected.items()},
        "precision_floor": float(precision_floor),
        "selection_rule": selection_rule,
    }


def build_estimators(y_train: pd.Series) -> dict[str, Any]:
    counts = y_train.value_counts()
    if 0 not in counts or 1 not in counts:
        raise ValueError("Training split must contain both classes")
    imbalance = float(counts[0] / counts[1])
    cpu_count = max(1, min(os.cpu_count() or 2, 4))
    return {
        "random_forest": RandomForestClassifier(
            n_estimators=300,
            class_weight="balanced_subsample",
            random_state=RANDOM_STATE,
            n_jobs=cpu_count,
        ),
        "xgboost": XGBClassifier(
            n_estimators=300,
            max_depth=5,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            scale_pos_weight=imbalance,
            objective="binary:logistic",
            eval_metric="logloss",
            tree_method="hist",
            random_state=RANDOM_STATE,
            n_jobs=cpu_count,
        ),
    }


def evaluate_model(
    model: Pipeline,
    X_test: pd.DataFrame,
    y_test: pd.Series,
    threshold: float,
) -> dict[str, Any]:
    probabilities = model.predict_proba(X_test)[:, 1]
    predictions = (probabilities >= threshold).astype(int)
    return {
        "accuracy": round(float(accuracy_score(y_test, predictions)), 6),
        "precision": round(float(precision_score(y_test, predictions, zero_division=0)), 6),
        "recall": round(float(recall_score(y_test, predictions, zero_division=0)), 6),
        "f1_score": round(float(f1_score(y_test, predictions, zero_division=0)), 6),
        "roc_auc": round(float(roc_auc_score(y_test, probabilities)), 6),
        "pr_auc": round(float(average_precision_score(y_test, probabilities)), 6),
        "confusion_matrix": confusion_matrix(y_test, predictions).tolist(),
        "test_rows": int(len(y_test)),
        "decision_threshold": float(threshold),
    }


def _atomic_joblib_dump(model: Pipeline, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=f".{destination.stem}-", suffix=".tmp", dir=destination.parent, delete=False
    ) as stream:
        temporary = Path(stream.name)
    try:
        joblib.dump(model, temporary)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def train_pipeline(refresh_data: bool = False) -> dict[str, Any]:
    dataset_path = download_dataset(refresh=refresh_data)
    raw = pd.read_csv(dataset_path)
    frame = validate_dataset(raw)
    X_train, X_cal, X_test, y_train, y_cal, y_test = split_dataset(frame)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    for name, split in (
        ("train", (X_train, y_train)),
        ("calibration", (X_cal, y_cal)),
        ("test", (X_test, y_test)),
    ):
        X_part, y_part = split
        output = X_part.copy()
        output[TARGET_COLUMN] = y_part.to_numpy()
        output.to_csv(PROCESSED_DIR / f"{name}.csv", index=False)

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    run_timestamp = datetime.now(timezone.utc).isoformat()
    dataset_hash = sha256_file(dataset_path)
    estimators = build_estimators(y_train)
    thresholds: dict[str, Any] = {}
    manifest: dict[str, Any] = {
        "platform": "Model Routing & Resilience",
        "dataset": {
            "name": "AI4I 2020 Predictive Maintenance Dataset",
            "provider": "UCI Machine Learning Repository",
            "uci_dataset_id": 601,
            "source": "https://archive.ics.uci.edu/dataset/601/ai4i+2020+predictive+maintenance+dataset",
            "rows": int(len(frame)),
            "sha256": dataset_hash,
        },
        "training": {
            "trained_at_utc": run_timestamp,
            "random_state": RANDOM_STATE,
            "split": {"train": 0.60, "calibration": 0.20, "test": 0.20},
            "train_rows": int(len(X_train)),
            "calibration_rows": int(len(X_cal)),
            "test_rows": int(len(X_test)),
            "features": FEATURE_COLUMNS,
            "target": TARGET_COLUMN,
            "threshold_selection": "calibration partition only; final metrics on untouched test partition",
        },
        "models": {},
    }

    print("\n=== Independent model training ===")
    print(f"Dataset rows: {len(frame):,}; train/calibration/test: {len(X_train):,}/{len(X_cal):,}/{len(X_test):,}")
    for model_name, estimator in estimators.items():
        print(f"\nTraining {model_name}...")
        pipeline = Pipeline([
            ("preprocessor", build_preprocessor()),
            ("classifier", estimator),
        ])
        pipeline.fit(X_train, y_train)

        calibration_probabilities = pipeline.predict_proba(X_cal)[:, 1]
        selected = select_threshold(y_cal, calibration_probabilities)
        metrics = evaluate_model(pipeline, X_test, y_test, selected["threshold"])

        artifact_path = ARTIFACT_DIR / f"{model_name}.joblib"
        _atomic_joblib_dump(pipeline, artifact_path)
        thresholds[model_name] = {
            "selected_threshold": selected["threshold"],
            "selection_metrics": selected,
        }
        manifest["models"][model_name] = {
            "artifact": artifact_path.relative_to(ROOT).as_posix(),
            "artifact_sha256": sha256_file(artifact_path),
            "threshold": selected,
            "test_metrics": metrics,
        }
        print(
            f"{model_name}: threshold={selected['threshold']:.2f}, "
            f"precision={metrics['precision']:.3f}, recall={metrics['recall']:.3f}, "
            f"F1={metrics['f1_score']:.3f}, PR-AUC={metrics['pr_auc']:.3f}"
        )

    thresholds_path = ARTIFACT_DIR / "thresholds.json"
    thresholds_path.write_text(json.dumps(thresholds, indent=2) + "\n", encoding="utf-8")
    manifest_path = ARTIFACT_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print("\nTraining pipeline completed.")
    print(f"Artifacts: {ARTIFACT_DIR}")
    print(f"Thresholds: {thresholds_path}")
    print(f"Manifest: {manifest_path}")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh-data",
        action="store_true",
        help="Download a fresh copy of AI4I 2020 before training.",
    )
    args = parser.parse_args()
    train_pipeline(refresh_data=args.refresh_data)


if __name__ == "__main__":
    main()
