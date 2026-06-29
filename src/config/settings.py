from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # NVIDIA NIM
    nvidia_api_key: str = Field(default="nvapi-placeholder")
    nim_base_url: str = Field(default="https://integrate.api.nvidia.com/v1")

    # Redis
    redis_url: str = Field(default="redis://localhost:6379/0")
    redis_ttl_seconds: int = Field(default=86400)

    # Pipeline behaviour
    max_ba_clarification_rounds: int = Field(default=2)
    max_ba_critic_revisions: int = Field(default=2)
    max_pm_critic_revisions: int = Field(default=1)
    ba_quality_threshold: int = Field(default=70)
    pm_quality_threshold: int = Field(default=80)

    # Timeouts and retries
    nim_request_timeout_seconds: int = Field(default=300)
    nim_max_retries: int = Field(default=1)

    # Demo mode — generates only the 4 essential docs via LLM; the rest are
    # filled from already-computed state. Cuts docs runtime roughly in half
    # on the throttled free tier. Set FAST_DEMO_MODE=false for full output.
    fast_demo_mode: bool = Field(default=True)

    # Application
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8000)
    log_level: str = Field(default="INFO")

    # Estimation — hourly rates in USD
    rate_backend_low: float = Field(default=50.0)
    rate_backend_high: float = Field(default=120.0)
    rate_frontend_low: float = Field(default=45.0)
    rate_frontend_high: float = Field(default=110.0)
    rate_devops_low: float = Field(default=60.0)
    rate_devops_high: float = Field(default=130.0)


settings = Settings()
