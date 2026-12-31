"""Validate independently trained models before starting model services."""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "models" / "artifacts"
REQUIRED = [ARTIFACTS / "random_forest.joblib", ARTIFACTS / "xgboost.joblib", ARTIFACTS / "thresholds.json", ARTIFACTS / "manifest.json"]
missing = [path for path in REQUIRED if not path.is_file()]
if missing:
    print("Model preflight failed. Run `python -m model_pipeline.train` first.")
    for path in missing:
        print(f" - {path.relative_to(ROOT)}")
    sys.exit(1)
try:
    thresholds = json.loads((ARTIFACTS / "thresholds.json").read_text(encoding="utf-8"))
    manifest = json.loads((ARTIFACTS / "manifest.json").read_text(encoding="utf-8"))
    for name in ("random_forest", "xgboost"):
        if name not in thresholds or "selected_threshold" not in thresholds[name]:
            raise ValueError(f"Missing selected threshold for {name}")
        if name not in manifest.get("models", {}):
            raise ValueError(f"Missing manifest entry for {name}")
        threshold = float(thresholds[name]["selected_threshold"])
        if not 0.0 <= threshold <= 1.0:
            raise ValueError(f"Invalid threshold for {name}: {threshold}")
        expected_hash = manifest["models"][name].get("artifact_sha256")
        actual_hash = hashlib.sha256((ARTIFACTS / f"{name}.joblib").read_bytes()).hexdigest()
        if expected_hash != actual_hash:
            raise ValueError(f"Artifact hash mismatch for {name}; rerun model training")
except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as exc:
    print(f"Model artifact validation failed: {exc}")
    sys.exit(1)
print("Model preflight passed: both artifacts, thresholds and manifest hashes are valid.")
