"""Shared feature schema for training and inference.

This module deliberately has no dependency on experiment tracking, model
registries, release management, or external model-lifecycle systems.
"""
from __future__ import annotations

import pandas as pd

FEATURE_COLUMNS = [
    "Type",
    "Air temperature",
    "Process temperature",
    "Rotational speed",
    "Torque",
    "Tool wear",
]

NUMERIC_FEATURES = FEATURE_COLUMNS[1:]
CATEGORICAL_FEATURES = ["Type"]
TARGET_COLUMN = "Machine failure"
VALID_MACHINE_TYPES = {"L", "M", "H"}

INPUT_FIELD_TO_COLUMN = {
    "type": "Type",
    "air_temperature": "Air temperature",
    "process_temperature": "Process temperature",
    "rotational_speed": "Rotational speed",
    "torque": "Torque",
    "tool_wear": "Tool wear",
}

FEATURE_BOUNDS = {
    "Air temperature": (250.0, 350.0),
    "Process temperature": (250.0, 400.0),
    "Rotational speed": (0.0, 10000.0),
    "Torque": (0.0, 200.0),
    "Tool wear": (0.0, 300.0),
}


def build_features(payload: object) -> pd.DataFrame:
    """Convert a validated API payload or dict into the model feature frame."""
    if hasattr(payload, "model_dump"):
        values = payload.model_dump()
    elif isinstance(payload, dict):
        values = payload
    else:
        raise TypeError("payload must be a mapping or a Pydantic model")

    missing = [field for field in INPUT_FIELD_TO_COLUMN if field not in values]
    if missing:
        raise ValueError(f"Missing model input fields: {missing}")

    record = {
        INPUT_FIELD_TO_COLUMN[field]: values[field]
        for field in INPUT_FIELD_TO_COLUMN
    }
    return pd.DataFrame([record], columns=FEATURE_COLUMNS)
