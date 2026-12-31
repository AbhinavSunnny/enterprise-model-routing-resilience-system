"""Application configuration shared by API, ML training and runtime services."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    APP_NAME: str = "Enterprise Model Routing Resilience System"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_VERSION: str = "v1"

    # Existing Project 06/09 model and tracking configuration.
    MLFLOW_TRACKING_URI: str = f"sqlite:///{PROJECT_ROOT / 'ml' / 'tracking' / 'mlflow.db'}"
    MLFLOW_EXPERIMENT_NAME: str = "manufacturing-failure-prediction"
    PROJECT09_MLFLOW_EXPERIMENT_NAME: str = "project09-model-release-monitoring"
    PRIMARY_MODEL_NAME: str = "random_forest"
    BACKUP_MODEL_NAME: str = "xgboost"
    PRIMARY_MODEL_PATH: str = str(PROJECT_ROOT / "ml" / "artifacts" / "random_forest.joblib")
    BACKUP_MODEL_PATH: str = str(PROJECT_ROOT / "ml" / "artifacts" / "xgboost.joblib")
    THRESHOLDS_PATH: str = str(PROJECT_ROOT / "ml" / "evaluation" / "thresholds.json")
    PREDICTION_LOG_PATH: str = str(PROJECT_ROOT / "ml" / "prediction_log" / "predictions.db")
    AUDIT_DB_PATH: str = str(PROJECT_ROOT / "ml" / "prediction_log" / "audit.db")

    # Project 09 model release management remains available in Project 10.
    RELEASE_MODEL_NAME: str = "manufacturing-failure-primary"
    RELEASE_ARTIFACT_ROOT: str = str(PROJECT_ROOT / "ml" / "release_artifacts")
    RELEASE_CONTROL_TOKEN: str = ""
    RELEASE_MAX_CANARY_PERCENT: int = 50
    RELEASE_MIN_CANARY_REQUESTS: int = 20

    # Project 06 runtime readiness/failover.
    FAILOVER_COOLDOWN_SECONDS: float = 30.0
    HEALTH_CHECK_TTL_SECONDS: float = 30.0

    # Project 10 gateway -> independent model-service routing.
    ROUTING_PRIMARY_URL: str = "http://model-primary:8000"
    ROUTING_FALLBACK_URL: str = "http://model-fallback:8000"
    ROUTING_TIMEOUT_SECONDS: float = 3.0
    ROUTING_HEALTH_TIMEOUT_SECONDS: float = 0.75
    ROUTING_HEALTH_CACHE_TTL_SECONDS: float = 1.0
    ROUTING_MAX_RETRIES_PER_SERVICE: int = 1
    ROUTING_CIRCUIT_FAILURE_THRESHOLD: int = 2
    ROUTING_CIRCUIT_RECOVERY_SECONDS: float = 15.0
    ROUTING_POLICY: str = "least_loaded"
    ROUTING_MODEL_MAX_IN_FLIGHT: int = 8
    ROUTING_IDEMPOTENCY_DB_PATH: str = str(PROJECT_ROOT / "ml" / "prediction_log" / "routing_requests.db")
    ROUTING_IDEMPOTENCY_STALE_SECONDS: float = 120.0

    # Used only by the independent model-service process.
    ROUTING_MODEL_NAME: str = "random_forest"
    ROUTING_MODEL_PATH: str = str(PROJECT_ROOT / "ml" / "artifacts" / "random_forest.joblib")
    ROUTING_MODEL_THRESHOLD_KEY: str = "random_forest"

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
