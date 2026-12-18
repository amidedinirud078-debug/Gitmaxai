import pytest
from pydantic import ValidationError

from app.config import Settings


def test_production_rejects_default_secret():
    with pytest.raises(ValidationError):
        Settings(app_env="production")


def test_production_rejects_short_secret():
    with pytest.raises(ValidationError):
        Settings(app_env="production", app_secret_key="too-short-secret")


def test_production_accepts_unique_long_secret():
    settings = Settings(
        app_env="production",
        app_secret_key="unique-production-secret-value-with-more-than-32-chars",
        cors_origins="https://app.example.com",
    )
    assert settings.secure_cookies is True
    assert settings.cors_origin_list == ["https://app.example.com"]


def test_development_cookie_is_not_marked_secure():
    settings = Settings(app_env="development")
    assert settings.secure_cookies is False
