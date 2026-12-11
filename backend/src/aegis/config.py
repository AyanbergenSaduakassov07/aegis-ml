from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AEGIS_", env_file=".env", extra="ignore"
    )

    database_url: str = (
        "postgresql+psycopg://aegis:aegis-dev-only@127.0.0.1:55432/aegis"
    )
    data_dir: Path = REPO_ROOT / ".aegis-data"
    # Bumping this invalidates every existing approval (see release_service.verify_deployable).
    policy_version: str = "2026-12-11.1"
    min_accuracy: float = 0.90
    max_regression: float = 0.02  # allowed accuracy drop vs. current production release
    serve_start_timeout_s: float = 90.0
    gateway_timeout_s: float = 10.0
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def mlflow_tracking_uri(self) -> str:
        return f"sqlite:///{self.data_dir / 'mlflow.db'}"

    @property
    def mlflow_artifact_root(self) -> str:
        return (self.data_dir / "mlartifacts").as_uri()

    @property
    def bentoml_home(self) -> Path:
        return self.data_dir / "bentoml"


@lru_cache
def get_settings() -> Settings:
    return Settings()
