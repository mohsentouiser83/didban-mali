"""Installation settings loaded from the environment.

Each environment (development, test, production) uses its own database and
private storage. Production refuses insecure defaults at startup.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DIDBAN_", extra="ignore")

    environment: Environment = "development"
    production: bool = False
    # Restricted application role. Used by the API and worker.
    database_url: SecretStr = Field(
        default=SecretStr("postgresql+psycopg://didban_app@127.0.0.1:55440/didban")
    )
    # Owner role. Used only by the migration command.
    migration_database_url: SecretStr | None = None
    web_origin: str = "http://127.0.0.1:3000"
    allow_all_origins: bool = False
    private_storage_dir: Path = Path("var/day0/private")
    telegram_bot_token: SecretStr | None = None
    bale_bot_token: SecretStr | None = None
    telegram_gateway_key: SecretStr | None = None
    bale_gateway_key: SecretStr | None = None
    model_gateway_url: str | None = None
    model_gateway_token: SecretStr | None = None
    ai_provider: str = ""
    ai_base_url: str = ""
    ai_api_key: SecretStr | None = None
    ai_model: str = ""
    ai_transcription_model: str = ""
    ai_daily_inference_attempt_limit: int | None = Field(default=None, ge=0)
    email_smtp_host: str | None = None
    email_smtp_from: str | None = None
    email_smtp_username: str | None = None
    email_smtp_password: SecretStr | None = None
    email_smtp_port: int = Field(default=0, ge=0, le=65535)
    email_smtp_tls: Literal["implicit_tls", "starttls"] = "implicit_tls"
    worker_poll_seconds: float = Field(default=2.0, gt=0)
    worker_batch_size: int = Field(default=20, ge=1, le=500)

    @field_validator("ai_daily_inference_attempt_limit", mode="before")
    @classmethod
    def _optional_inference_limit(cls, raw: object) -> object:
        return None if raw == "" else raw

    @model_validator(mode="after")
    def _check_environment(self) -> Settings:
        if self.production and self.environment != "production":
            raise ValueError("DIDBAN_PRODUCTION=true requires DIDBAN_ENVIRONMENT=production")
        if self.environment == "production":
            if not self.production:
                raise ValueError("production environment requires DIDBAN_PRODUCTION=true")
            if not self.web_origin.startswith("https://"):
                raise ValueError("production requires an HTTPS DIDBAN_WEB_ORIGIN")
            if self.allow_all_origins:
                raise ValueError("production cannot enable DIDBAN_ALLOW_ALL_ORIGINS")
        return self

    @property
    def migration_url(self) -> str:
        source = self.migration_database_url or self.database_url
        return source.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    return Settings()
