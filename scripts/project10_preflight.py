"""Check local files needed to start the Project 10 Docker Compose stack."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    ROOT / "ml/artifacts/random_forest.joblib",
    ROOT / "ml/artifacts/xgboost.joblib",
    ROOT / "ml/evaluation/thresholds.json",
]
missing = [path for path in REQUIRED if not path.is_file()]
if missing:
    print("Project 10 preflight failed. Missing required Project 09 artifacts:")
    for path in missing:
        print(f" - {path.relative_to(ROOT)}")
    print("Restore/train/export the Project 09 model artifacts before starting containers.")
    sys.exit(1)

thresholds_path = ROOT / "ml/evaluation/thresholds.json"
try:
    thresholds = json.loads(thresholds_path.read_text(encoding="utf-8"))
    for key in ("random_forest", "xgboost"):
        if key not in thresholds or "selected_threshold" not in thresholds[key]:
            raise ValueError(f"Missing selected_threshold for {key}")
except (json.JSONDecodeError, ValueError) as exc:
    print(f"Invalid threshold file: {exc}")
    sys.exit(1)

print("Project 10 preflight passed.")
print(" - Random Forest primary artifact present")
print(" - XGBoost fallback artifact present")
print(" - Thresholds configured for both model services")
