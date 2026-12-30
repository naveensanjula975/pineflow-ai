from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../../.env"), extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "PineFlow AI"
    app_url: str = "http://localhost:3000"
    log_level: str = "INFO"

    supabase_url: str = ""
    supabase_jwks_url: str = ""

    database_url: str = Field(min_length=1)
    redis_url: str = Field(min_length=1)

    ai_provider: Literal["mock", "anthropic"] = "mock"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = ""
    ai_daily_request_limit: int = Field(default=100, ge=1)
    ai_timeout_seconds: float = Field(default=180, gt=0)
    ai_input_cost_per_mtok: float | None = None
    ai_output_cost_per_mtok: float | None = None

    webhook_public_base_url: str = "http://localhost:8000"
    webhook_ip_allowlist_enabled: bool = False

    enable_paper_trading: bool = True
    enable_testnet_trading: bool = False
    enable_live_trading: bool = False

    demo_mode: bool = False
    demo_jwt_secret: SecretStr | None = None

    @field_validator(
        "anthropic_api_key",
        "ai_input_cost_per_mtok",
        "ai_output_cost_per_mtok",
        "demo_jwt_secret",
        mode="before",
    )
    @classmethod
    def empty_means_unset(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def check_consistency(self) -> Self:
        if self.enable_live_trading:
            raise ValueError("ENABLE_LIVE_TRADING=true is refused: this build has no live trading adapter")
        if self.enable_testnet_trading:
            raise ValueError("ENABLE_TESTNET_TRADING=true is refused: the testnet adapter is not implemented")
        if self.ai_provider == "anthropic" and not (self.anthropic_api_key and self.anthropic_model):
            raise ValueError("AI_PROVIDER=anthropic needs ANTHROPIC_API_KEY and ANTHROPIC_MODEL")
        if self.demo_mode and (
            self.demo_jwt_secret is None or len(self.demo_jwt_secret.get_secret_value()) < 32
        ):
            raise ValueError("DEMO_MODE needs a DEMO_JWT_SECRET of at least 32 characters")
        if self.app_env == "production":
            problems = [
                name
                for name, bad in {
                    "DEMO_MODE must be false": self.demo_mode,
                    "SUPABASE_URL is required": not self.supabase_url,
                    "AI_PROVIDER must not be mock": self.ai_provider == "mock",
                    "WEBHOOK_PUBLIC_BASE_URL must use https": not self.webhook_public_base_url.startswith(
                        "https://"
                    ),
                    "APP_URL must use https": not self.app_url.startswith("https://"),
                }.items()
                if bad
            ]
            if problems:
                raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self

    @property
    def jwks_url(self) -> str:
        return self.supabase_jwks_url or f"{self.supabase_url}/auth/v1/.well-known/jwks.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
