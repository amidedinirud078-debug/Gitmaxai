from functools import lru_cache
from urllib.parse import urlparse

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    app_secret_key: str = "development-only-change-me-please-32-chars"
    database_url: str = "sqlite+aiosqlite:///./opbrain.db"
    access_token_expire_minutes: int = Field(default=30, ge=5, le=120)
    refresh_token_expire_days: int = Field(default=30, ge=1, le=90)
    cors_origins: str = "http://localhost:3000"
    ai_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""
    ai_providers_json: str = ""
    ai_routing_allow_paid: bool = False
    refresh_cookie_name: str = "opbrain_refresh"
    github_client_id: str = ""
    github_client_secret: str = ""
    github_redirect_uri: str = ""
    github_token_encryption_key: str = ""
    github_expected_login: str = ""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    @model_validator(mode="after")
    def validate_security_settings(self):
        if self.app_env.lower() in {"production", "prod"}:
            if len(self.app_secret_key) < 32:
                raise ValueError("APP_SECRET_KEY must be at least 32 characters in production")
            if self.app_secret_key == "development-only-change-me-please-32-chars":
                raise ValueError("APP_SECRET_KEY must be replaced before production")
            origins = self.cors_origin_list
            if not origins:
                raise ValueError("CORS_ORIGINS must contain the trusted frontend origin in production")
            for origin in origins:
                parsed = urlparse(origin)
                if parsed.scheme != "https" or not parsed.netloc or parsed.hostname in {"localhost", "127.0.0.1"}:
                    raise ValueError("Production CORS origins must be valid HTTPS origins")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [v.strip().rstrip("/") for v in self.cors_origins.split(",") if v.strip()]

    @property
    def secure_cookies(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}

    @property
    def async_database_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+asyncpg://", 1)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
