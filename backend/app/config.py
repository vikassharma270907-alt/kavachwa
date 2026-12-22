"""Application settings loaded from environment with safe local mock defaults."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """KavachWA configuration supporting mock-first local development."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "dev"
    PUBLIC_BASE_URL: str = "http://127.0.0.1:8000"
    DATABASE_URL: str = "sqlite:///./kavachwa.db"
    DEMO_WAIT_SECONDS: int = 120

    # Kipps.ai integration (blank/placeholder keeps local runs at 0 credit usage)
    KIPPS_API_KEY: str = ""
    KIPPS_WORKFLOW_COD_VERIFY_URL: str = ""
    KIPPS_WORKFLOW_NDR_RESCUE_URL: str = ""
    KIPPS_WORKFLOW_UPI_CONFIRMED_URL: str = ""
    KIPPS_TOOL_SHARED_SECRET: str = ""
    KIPPS_INBOX_URL: str = "https://app.kipps.ai/inbox"

    # Razorpay UPI incentive configuration
    RAZORPAY_MOCK_MODE: bool = True
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = "dev_razorpay_webhook_secret"
    UPI_DISCOUNT_INR: int = 75
    UPI_MIN_ORDER_INR: int = 999

    # Courier / Shiprocket integration
    MOCK_COURIER_MODE: bool = True
    SHIPROCKET_EMAIL: str = ""
    SHIPROCKET_PASSWORD: str = ""
    COURIER_WEBHOOK_API_KEY: str = ""

    # CORS allowed origins (comma-separated)
    ALLOWED_ORIGINS: str = (
        "http://127.0.0.1:5173,http://localhost:5173,"
        "http://127.0.0.1:4173,http://localhost:4173"
    )

    # Optional Voicebox synthesis URL
    VOICEBOX_URL: str = "http://127.0.0.1:17493"


settings = Settings()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return settings
