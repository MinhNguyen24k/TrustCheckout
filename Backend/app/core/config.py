"""Application settings (Phase 2).

All configuration comes from environment variables, loaded from
``Backend/.env`` in local development. ``Backend/.env.example`` lists
every variable with a safe, non-secret example value. Never commit a
real ``.env`` file or a real secret — the repository ``.gitignore``
already ignores ``*.env``.

Phase 2 adds the JWT / session / email-verification settings. The
``jwt_secret`` default is a DEV-ONLY placeholder: it lets the skeleton
boot and the tests run without a secret, and it MUST be replaced by a
long random secret from the deployment environment in production.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """TrustCheckout Backend settings. Defaults are local-dev only."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    environment: str = "development"
    app_name: str = "trustcheckout-backend"
    api_v1_prefix: str = "/api/v1"

    # Database and cache URLs. The URLs below point at the services
    # defined in Infra/docker-compose.yml.
    database_url: str = "postgresql+psycopg://trustcheckout:trustcheckout@localhost:5432/trustcheckout"
    redis_url: str = "redis://localhost:6379/0"

    # --- Phase 2: authentication -------------------------------------
    # DEV-ONLY default. Set a long random JWT_SECRET in every real
    # environment; never ship this value to production.
    jwt_secret: str = "dev-only-change-me-in-production-do-not-use-in-prod"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    email_verification_expire_hours: int = 24
    frontend_url: str = "http://localhost:5173"
    # False = no SMTP configured: register/resend responses include a
    # dev-only verification_url (see docs/decisions/phase2-auth.md).
    # Set True once real email sending exists, and the dev-only URL
    # must never be returned.
    smtp_configured: bool = False

    # --- Phase 4: data management ------------------------------------
    # Local object-storage root for uploaded CSVs. A relative path
    # is resolved against the repository root (the parent of
    # Backend/) by app/core/storage.py, so the default
    # ``Infra/storage`` works no matter which directory the server
    # is started from. In Docker Compose STORAGE_PATH is set to
    # ``/data/storage`` (a named volume shared by backend + worker).
    storage_path: str = "Infra/storage"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
