"""Configuration for the standalone Model Routing & Resilience service."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    APP_NAME: str = "Model Routing & Resilience"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_VERSION: str = "v1"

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

    ROUTING_AUDIT_DB_PATH: str = str(PROJECT_ROOT / "runtime" / "routing_audit.sqlite")
    ROUTING_IDEMPOTENCY_DB_PATH: str = str(PROJECT_ROOT / "runtime" / "routing_requests.sqlite")
    ROUTING_IDEMPOTENCY_STALE_SECONDS: float = 120.0

    ROUTING_MODEL_NAME: str = "random_forest"
    ROUTING_MODEL_PATH: str = str(PROJECT_ROOT / "models" / "artifacts" / "random_forest.joblib")
    ROUTING_MODEL_THRESHOLD_KEY: str = "random_forest"
    THRESHOLDS_PATH: str = str(PROJECT_ROOT / "models" / "artifacts" / "thresholds.json")

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
