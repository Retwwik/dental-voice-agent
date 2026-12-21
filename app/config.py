import os
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import make_url

DEV_JWT_SECRET = "development-only-jwt-secret-never-use-in-production"
DEFAULT_DB_PASSWORDS = {None, "", "dental", "dental_app"}
MIN_SECRET_LENGTH = 32
DEV_ORIGIN = "http://localhost:3000"  # make web


class Settings(BaseSettings):
    """Defaults suit local development only; check_settings refuses them in production."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Production unless told otherwise, so forgetting it fails safely.
    app_env: Literal["development", "production"] = "production"
    # The API's restricted role. Row-level security applies to it.
    database_url: str = "postgresql+psycopg://dental_app:dental_app@127.0.0.1:5432/dental"
    # The tables' owner, for migrations and local commands. The API itself does not need it.
    migration_database_url: str = "postgresql+psycopg://dental:dental@127.0.0.1:5432/dental"
    # Also the number of worker threads, so a request never waits for a connection.
    db_pool_size: int = 20
    jwt_secret: str = DEV_JWT_SECRET
    # Comma-separated origins of browser apps, such as https://app.example.com. When it is not set,
    # development allows DEV_ORIGIN and production allows none.
    cors_origins: str | None = None

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def allowed_origins(self) -> list[str]:
        if self.cors_origins is None:
            return [] if self.is_production else [DEV_ORIGIN]
        origins = (origin.strip().rstrip("/") for origin in self.cors_origins.split(","))
        return [origin for origin in origins if origin]


class UnsafeSettings(RuntimeError):
    """Names the settings at fault, never their values."""


def load_settings() -> Settings:
    """Production reads real environment variables only, never a .env file."""
    if os.environ.get("APP_ENV", "production") == "production":
        return Settings(_env_file=None)
    return Settings()


def check_settings(settings: Settings) -> None:
    """Called when the API starts."""
    problems = []
    if any("*" in origin for origin in settings.allowed_origins):
        problems.append("CORS_ORIGINS must list exact origins, without wildcards")
    if settings.is_production:
        if settings.jwt_secret == DEV_JWT_SECRET or len(settings.jwt_secret) < MIN_SECRET_LENGTH:
            problems.append(f"JWT_SECRET must be set to {MIN_SECRET_LENGTH} or more random chars")
        if make_url(settings.database_url).password in DEFAULT_DB_PASSWORDS:
            problems.append("DATABASE_URL must be set, with a password that is not a default")
        if not all(origin.startswith("https://") for origin in settings.allowed_origins):
            problems.append("CORS_ORIGINS must use https")
    if problems:
        raise UnsafeSettings(
            f"refusing to start with APP_ENV={settings.app_env}: {'; '.join(problems)}."
            " For local development, set APP_ENV=development (make run does)."
        )


settings = load_settings()
