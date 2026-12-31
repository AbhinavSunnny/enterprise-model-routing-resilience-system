import numpy as np
import pandas as pd
import pytest

from model_pipeline.schema import FEATURE_COLUMNS, build_features
from model_pipeline.train import select_threshold, split_dataset, validate_dataset


def _sample_frame(rows=100):
    rng = np.random.default_rng(42)
    frame = pd.DataFrame({
        "Type": np.where(np.arange(rows) % 3 == 0, "L", np.where(np.arange(rows) % 3 == 1, "M", "H")),
        "Air temperature": rng.uniform(290, 310, rows),
        "Process temperature": rng.uniform(300, 320, rows),
        "Rotational speed": rng.uniform(1000, 2000, rows),
        "Torque": rng.uniform(20, 60, rows),
        "Tool wear": rng.uniform(0, 200, rows),
        "Machine failure": np.array([0, 1] * (rows // 2)),
    })
    return frame


def test_feature_builder_uses_training_schema_order():
    payload = {
        "type": "L",
        "air_temperature": 300,
        "process_temperature": 310,
        "rotational_speed": 1500,
        "torque": 40,
        "tool_wear": 10,
    }
    features = build_features(payload)
    assert list(features.columns) == FEATURE_COLUMNS
    assert features.iloc[0]["Type"] == "L"
    assert features.iloc[0]["Tool wear"] == 10


def test_dataset_validation_selects_only_model_features_and_target():
    validated = validate_dataset(_sample_frame())
    assert list(validated.columns) == FEATURE_COLUMNS + ["Machine failure"]
    assert len(validated) == 100


def test_dataset_validation_rejects_invalid_machine_type():
    frame = _sample_frame()
    frame.loc[0, "Type"] = "X"
    with pytest.raises(ValueError, match="Unexpected machine types"):
        validate_dataset(frame)


def test_dataset_validation_rejects_missing_values():
    frame = _sample_frame()
    frame.loc[0, "Torque"] = np.nan
    with pytest.raises(ValueError, match="missing values"):
        validate_dataset(frame)


def test_stratified_split_is_60_20_20_and_preserves_both_classes():
    frame = validate_dataset(_sample_frame(200))
    X_train, X_cal, X_test, y_train, y_cal, y_test = split_dataset(frame)
    assert (len(X_train), len(X_cal), len(X_test)) == (120, 40, 40)
    assert all(y.nunique() == 2 for y in (y_train, y_cal, y_test))


def test_threshold_selector_honors_precision_floor_when_possible():
    y = np.array([0, 0, 0, 1, 1, 1])
    probabilities = np.array([0.05, 0.20, 0.40, 0.60, 0.80, 0.95])
    selected = select_threshold(y, probabilities, precision_floor=0.5)
    assert selected["precision"] >= 0.5
    assert "precision >= 0.50" in selected["selection_rule"]


def test_threshold_selector_rejects_invalid_probabilities():
    with pytest.raises(ValueError, match="between 0 and 1"):
        select_threshold([0, 1], np.array([0.2, 1.5]))
