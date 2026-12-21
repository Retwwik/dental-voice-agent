import os
import subprocess
import sys

import pytest

from app.config import DEV_JWT_SECRET, Settings, UnsafeSettings, check_settings

GOOD = {
    "app_env": "production",
    "database_url": "postgresql+psycopg://dental_app:a-real-password@db/dental",
    "jwt_secret": "x" * 32,
    "cors_origins": "https://app.example.com, https://admin.example.com/",
}


def test_good_production_settings_pass():
    settings = Settings(_env_file=None, **GOOD)
    check_settings(settings)
    assert settings.allowed_origins == ["https://app.example.com", "https://admin.example.com"]


@pytest.mark.parametrize(
    "bad",
    [
        {"jwt_secret": DEV_JWT_SECRET},
        {"jwt_secret": "short"},
        {"database_url": "postgresql+psycopg://dental_app:dental_app@db/dental"},
        {"database_url": "postgresql+psycopg://dental_app@db/dental"},
        {"cors_origins": "*"},
        {"cors_origins": "http://app.example.com"},
    ],
)
def test_unsafe_production_settings_are_refused(bad):
    with pytest.raises(UnsafeSettings) as error:
        check_settings(Settings(_env_file=None, **GOOD | bad))
    assert "a-real-password" not in str(error.value)


def test_wildcard_origins_are_refused_in_development_too():
    with pytest.raises(UnsafeSettings):
        check_settings(Settings(_env_file=None, app_env="development", cors_origins="*"))


def test_the_app_refuses_to_start_without_configuration():
    """APP_ENV is unset, so it counts as production."""
    names = ("APP_ENV", "DATABASE_URL", "JWT_SECRET", "CORS_ORIGINS")
    env = {key: value for key, value in os.environ.items() if key not in names}
    result = subprocess.run(
        [sys.executable, "-c", "import app.main"], env=env, capture_output=True, text=True
    )
    assert result.returncode != 0
    assert "JWT_SECRET" in result.stderr and "DATABASE_URL" in result.stderr


def test_cors_allows_only_configured_origins(client):
    def preflight(origin):
        headers = {"Origin": origin, "Access-Control-Request-Method": "POST"}
        return client.options("/health", headers=headers)

    allowed = preflight("https://app.example.com")
    assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"
    denied = preflight("https://evil.example.com")
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers
    assert (
        "Retry-After"
        in client.get("/health", headers={"Origin": "https://app.example.com"}).headers[
            "access-control-expose-headers"
        ]
    )


def test_only_development_allows_an_origin_by_default(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS")

    def origins(**fields):
        return Settings(_env_file=None, **fields).allowed_origins

    assert origins(app_env="development") == ["http://localhost:3000"]
    assert origins(app_env="development", cors_origins="") == []
    assert origins(app_env="production") == []
