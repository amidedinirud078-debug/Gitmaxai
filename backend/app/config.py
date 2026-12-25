from functools import lru_cache
from urllib.parse import urlparse

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Application
    app_env: str = "development"
    app_secret_key: str = "development-only-change-me-please-32-chars"
    app_base_url: str = "http://localhost:3000"
    database_url: str = "sqlite+aiosqlite:///./opbrain.db"
    access_token_expire_minutes: int = Field(default=30, ge=5, le=120)
    refresh_token_expire_days: int = Field(default=30, ge=1, le=90)
    cors_origins: str = "http://localhost:3000"
    refresh_cookie_name: str = "opbrain_refresh"
    encryption_key: str = ""

    # AI gateway (server-side only)
    ai_default_provider: str = "openai-compatible"
    ai_default_model: str = ""
    ai_gateway_base_url: str = ""
    ai_gateway_api_key: str = ""
    ai_models: str = ""
    ai_request_timeout_seconds: int = Field(default=60, ge=5, le=300)
    ai_max_retries: int = Field(default=1, ge=0, le=3)
    ai_allow_private_endpoints: bool = False
    # Legacy single-provider names kept for compatibility
    ai_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""
    openai_api_key: str = ""

    # GitHub App (per-user, least privilege)
    github_app_id: str = ""
    github_app_slug: str = ""
    github_private_key: str = ""
    github_webhook_secret: str = ""
    # Legacy Super Admin OAuth App
    github_client_id: str = ""
    github_client_secret: str = ""
    github_redirect_uri: str = ""
    github_token_encryption_key: str = ""
    github_expected_login: str = ""

    # Feature flags & limits
    enable_github_write: bool = True
    enable_agent_execution: bool = True
    enable_user_api_keys: bool = False
    max_agent_task_seconds: int = Field(default=120, ge=5, le=600)
    max_agent_tool_calls: int = Field(default=25, ge=1, le=100)
    max_upload_bytes: int = Field(default=1_048_576, ge=1024)
    rate_limit_per_minute: int = Field(default=60, ge=1, le=10000)
    login_rate_limit_per_minute: int = Field(default=10, ge=1, le=1000)

    # Observability
    log_level: str = "INFO"
    log_redaction_enabled: bool = True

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
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}

    @property
    def async_database_url(self) -> str:
        url = self.database_url
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+asyncpg://", 1)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    @property
    def credential_encryption_key(self) -> str:
        return self.github_token_encryption_key or self.encryption_key

    @property
    def gateway_base_url(self) -> str:
        return (self.ai_gateway_base_url or self.ai_base_url).rstrip("/")

    @property
    def gateway_api_key(self) -> str:
        return self.ai_gateway_api_key or self.ai_api_key or self.openai_api_key

    @property
    def gateway_default_model(self) -> str:
        return self.ai_default_model or self.ai_model

    @property
    def configured_models(self) -> list[dict]:
        """Allowed model list derived from server-side configuration only."""
        models: list[dict] = []
        seen: set[str] = set()
        for raw in self.ai_models.split(","):
            item = raw.strip()
            if not item:
                continue
            if ":" in item:
                model_id, label = item.split(":", 1)
            else:
                model_id, label = item, item
            model_id = model_id.strip()
            if model_id and model_id not in seen:
                seen.add(model_id)
                models.append({"id": model_id, "label": label.strip() or model_id, "provider": self.ai_default_provider})
        default_model = self.gateway_default_model
        if default_model and default_model not in seen:
            models.insert(0, {"id": default_model, "label": default_model, "provider": self.ai_default_provider})
        return models

    @property
    def github_app_configured(self) -> bool:
        return bool(self.github_app_id and self.github_app_slug and self.github_private_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
