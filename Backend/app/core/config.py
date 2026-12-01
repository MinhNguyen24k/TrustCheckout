"""Application settings (Phase 1 skeleton).

All configuration comes from environment variables, loaded from
``Backend/.env`` in local development. ``Backend/.env.example`` lists
every variable with a safe, non-secret example value. Never commit a
real ``.env`` file or a real secret — the repository ``.gitignore``
already ignores ``*.env``.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """TrustCheckout Backend settings. Defaults are local-dev only."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    environment: str = "development"
    app_name: str = "trustcheckout-backend"
    api_v1_prefix: str = "/api/v1"

    # Database and cache URLs. Phase 1 only declares them; no code
    # connects to PostgreSQL or Redis yet. The URLs below point at
    # the services defined in Infra/docker-compose.yml.
    database_url: str = "postgresql+psycopg://trustcheckout:trustcheckout@localhost:5432/trustcheckout"
    redis_url: str = "redis://localhost:6379/0"


@lru_cache
def get_settings() -> Settings:
    return Settings()
