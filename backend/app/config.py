"""Application settings loaded from environment with safe local mock defaults."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_RAZORPAY_WEBHOOK_SECRET = "dev_razorpay_webhook_secret"


class Settings(BaseSettings):
    """KavachWA configuration supporting mock-first local development."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "dev"
    AUTO_SEED_DEMO_ON_STARTUP: bool = True
    PUBLIC_BASE_URL: str = "http://127.0.0.1:8000"
    DATABASE_URL: str = "sqlite:///./kavachwa.db"
    DEMO_WAIT_SECONDS: int = 120

    # Kipps.AI integration (blank/placeholder keeps local runs at 0 credit usage)
    KIPPS_API_KEY: str = ""
    KIPPS_API_BASE_URL: str = "https://backend.kipps.ai"
    KIPPS_WORKFLOW_COD_VERIFY_URL: str = ""
    KIPPS_WORKFLOW_NDR_RESCUE_URL: str = ""
    KIPPS_WORKFLOW_UPI_CONFIRMED_URL: str = ""
    KIPPS_WORKFLOW_FOLLOWUP_URL: str = ""
    KIPPS_WORKFLOW_VOICE_FALLBACK_URL: str = ""
    KIPPS_WORKFLOW_OPS_ALERT_URL: str = ""
    KIPPS_TOOL_SHARED_SECRET: str = ""

    # When set, dashboard and simulator writes need the X-Admin-Token header.
    KAVACH_ADMIN_TOKEN: str = ""
    KIPPS_INBOX_URL: str = "https://app.kipps.ai/inbox"

    # Kipps Contacts CRM sync: off | mock | live. Mock records the exact upsert
    # payload in crm_sync_events without calling Kipps (zero credits).
    KIPPS_CRM_MODE: str = "mock"
    KIPPS_ESCALATION_ASSIGNEE_ID: str = ""
    # Live sends and CRM writes only reach phones on this list ("*" = any).
    # Empty means nothing is sent live, which protects credits during testing.
    KIPPS_SEND_ALLOWLIST: str = ""

    # Razorpay UPI incentive configuration
    RAZORPAY_MOCK_MODE: bool = True
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = DEFAULT_RAZORPAY_WEBHOOK_SECRET
    UPI_DISCOUNT_INR: int = 75
    UPI_MIN_ORDER_INR: int = 999

    # Storefront order-created webhook HMAC secret (optional in mock mode)
    ORDER_CREATED_WEBHOOK_SECRET: str = ""

    # Courier / Shiprocket integration
    MOCK_COURIER_MODE: bool = True
    SHIPROCKET_EMAIL: str = ""
    SHIPROCKET_PASSWORD: str = ""
    COURIER_WEBHOOK_SECRET: str = ""
    COURIER_WEBHOOK_API_KEY: str = ""

    # Automated follow-up cadence (seconds). Defaults are demo-speed; the
    # production cadence in the README is 2h / 6h / 24h.
    FOLLOWUP_SCHEDULER_ENABLED: bool = True
    FOLLOWUP_POLL_SECONDS: float = 2.0
    FOLLOWUP_REMINDER_SECONDS: int = 20
    FOLLOWUP_VOICE_SECONDS: int = 45
    FOLLOWUP_EXPIRY_SECONDS: int = 90
    FOLLOWUP_NDR_NUDGE_SECONDS: int = 30
    FOLLOWUP_FEEDBACK_SECONDS: int = 30
    MAX_VOICE_ATTEMPTS: int = 2

    # Escalation SLA minutes by priority
    SLA_P1_MINUTES: int = 30
    SLA_P2_MINUTES: int = 120
    SLA_P3_MINUTES: int = 240

    # Phone used by the 1-click simulators. Keep a fake number unless you have
    # allowlisted your own test phone for a live run.
    DEMO_BUYER_PHONE: str = "+919811104200"

    # CORS allowed origins (comma-separated)
    ALLOWED_ORIGINS: str = (
        "http://127.0.0.1:5173,http://localhost:5173,"
        "http://127.0.0.1:4173,http://localhost:4173"
    )

    # Optional Voicebox synthesis URL (demo pipeline only)
    VOICEBOX_URL: str = "http://127.0.0.1:17493"


settings = Settings()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return settings


def is_placeholder(value: str | None) -> bool:
    """True when a config value is blank or still the .env.example placeholder."""
    cleaned = (value or "").strip()
    return (not cleaned) or cleaned.upper().startswith("PASTE_")


def is_live_mode(cfg: Settings | None = None) -> bool:
    """True when any integration is configured outside mock mode."""
    target = cfg or settings
    crm_live = (target.KIPPS_CRM_MODE or "mock").strip().lower() == "live"
    return crm_live or (not target.RAZORPAY_MOCK_MODE) or (not target.MOCK_COURIER_MODE)


def is_prod_env(cfg: Settings | None = None) -> bool:
    """True when APP_ENV explicitly marks a production deployment."""
    target = cfg or settings
    return (target.APP_ENV or "").strip().lower() in {"prod", "production"}


def validate_production_secrets(cfg: Settings | None = None) -> None:
    """Fail fast outside mock mode (or in APP_ENV=production) if required secrets are unsafe."""
    target = cfg or settings
    prod = is_prod_env(target)
    if not is_live_mode(target) and not prod:
        return
    errors: list[str] = []
    rzp_secret = (target.RAZORPAY_WEBHOOK_SECRET or "").strip()
    if is_placeholder(rzp_secret) or rzp_secret == DEFAULT_RAZORPAY_WEBHOOK_SECRET:
        errors.append("RAZORPAY_WEBHOOK_SECRET must be set to a non-default secret")
    if is_placeholder(target.KIPPS_TOOL_SHARED_SECRET):
        errors.append("KIPPS_TOOL_SHARED_SECRET must be set")
    if is_placeholder(target.COURIER_WEBHOOK_SECRET) and is_placeholder(target.COURIER_WEBHOOK_API_KEY):
        errors.append("COURIER_WEBHOOK_SECRET must be set")
    if prod:
        if is_placeholder(target.ORDER_CREATED_WEBHOOK_SECRET):
            errors.append("ORDER_CREATED_WEBHOOK_SECRET must be set")
        if is_placeholder(target.KAVACH_ADMIN_TOKEN):
            errors.append("KAVACH_ADMIN_TOKEN must be set")
    if errors:
        raise RuntimeError(
            "Refusing to start outside mock mode with unsafe secrets: " + "; ".join(errors)
        )


def live_send_allowed(phone: str | None) -> bool:
    """Return True when a live Kipps send or CRM write may target this phone."""
    raw = (settings.KIPPS_SEND_ALLOWLIST or "").strip()
    if not raw or not phone:
        return False
    entries = {item.strip() for item in raw.split(",") if item.strip()}
    if "*" in entries:
        return True
    digits = "".join(ch for ch in phone if ch.isdigit())
    return any("".join(ch for ch in e if ch.isdigit()) == digits for e in entries)
