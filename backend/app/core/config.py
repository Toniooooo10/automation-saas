from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "development" or "production". Production refuses to start with unsafe config.
    ENVIRONMENT: str = "development"

    DATABASE_URL: str
    SECRET_KEY: str

    # Dashboard login (single-merchant pilot). Required in production.
    ADMIN_PASSWORD: str = ""
    SESSION_HOURS: int = 12

    # Public base URL of this API. Used for click/unsubscribe links inside emails.
    PUBLIC_API_URL: str = "http://localhost:8000"
    # Comma-separated list of origins allowed to call the API (the dashboard).
    FRONTEND_ORIGINS: str = "http://localhost:3000"

    # Shopify. Webhooks are verified with SHOPIFY_WEBHOOK_SECRET, falling back to
    # SHOPIFY_API_SECRET (custom apps sign webhooks with the API secret key).
    SHOPIFY_API_KEY: str = ""
    SHOPIFY_API_SECRET: str = ""
    SHOPIFY_WEBHOOK_SECRET: str = ""

    # Email (SendGrid). With no API key in development, emails are logged instead of sent.
    SENDGRID_API_KEY: str = ""
    STORE_NAME: str = "Our Store"
    FROM_EMAIL: str = ""
    FROM_NAME: str = ""
    REPLY_TO_EMAIL: str = ""
    # Physical mailing address of the sender. Required by CASL / CAN-SPAM.
    BUSINESS_ADDRESS: str = ""

    # Recovery sequence: hours after the customer's last checkout activity.
    EMAIL_DELAYS_HOURS: str = "1,24,72"
    # Optional discount code offered in the final email.
    FINAL_EMAIL_DISCOUNT_CODE: str = ""
    # Carts older than this are never emailed (protects against blasting old carts).
    MAX_CART_AGE_DAYS: int = 7
    WORKER_POLL_SECONDS: int = 60

    # ---------- Store details used in emails ----------
    STORE_URL: str = "https://example.com"
    STORE_TIMEZONE: str = "America/Toronto"
    BRAND_COLOR: str = "#8a6a5c"
    # Name used to sign emails ("- Maria, owner").
    OWNER_NAME: str = ""
    # Where the daily sales summary goes. Empty disables it.
    OWNER_EMAIL: str = ""
    REVIEW_URL: str = ""
    SIZE_GUIDE_URL: str = ""
    CROSS_SELL_URL: str = ""
    NEW_ARRIVALS_URL: str = ""

    # ---------- Flows ----------
    WELCOME_DISCOUNT_CODE: str = ""
    WINBACK_DISCOUNT_CODE: str = ""
    # A customer is "lapsed" this many days after their last order.
    WINBACK_DAYS: int = 120
    VIP_SPEND_THRESHOLD: float = 500
    # An order is credited to an email if placed within this many days of clicking it.
    ATTRIBUTION_DAYS: int = 5
    # Minimum hours between two marketing emails to the same customer.
    FREQUENCY_CAP_HOURS: int = 20
    # Marketing emails are held outside these local hours (24h clock).
    SEND_WINDOW_START_HOUR: int = 8
    SEND_WINDOW_END_HOUR: int = 21
    # Local hour after which the daily summary for yesterday is sent.
    DAILY_SUMMARY_HOUR: int = 7

    # ---------- Demo ----------
    # Portfolio demo: fake data, a "try the demo" login, simulate buttons, and no real email ever sent.
    DEMO_MODE: bool = False

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @property
    def email_delays(self) -> list[float]:
        return [float(h) for h in self.EMAIL_DELAYS_HOURS.split(",") if h.strip()]

    @property
    def frontend_origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.FRONTEND_ORIGINS.split(",") if o.strip()]

    @property
    def webhook_secret(self) -> str:
        return self.SHOPIFY_WEBHOOK_SECRET or self.SHOPIFY_API_SECRET

    def production_problems(self) -> list[str]:
        problems = []
        demo = self.DEMO_MODE
        if len(self.SECRET_KEY) < 32:
            problems.append("SECRET_KEY must be at least 32 characters")
        if len(self.ADMIN_PASSWORD) < 12:
            problems.append("ADMIN_PASSWORD must be at least 12 characters")
        if not demo and not self.webhook_secret:
            problems.append("SHOPIFY_WEBHOOK_SECRET (or SHOPIFY_API_SECRET) is required")
        for name in ("SENDGRID_API_KEY", "FROM_EMAIL", "BUSINESS_ADDRESS"):
            if not demo and not getattr(self, name):
                problems.append(f"{name} is required")
        if not self.PUBLIC_API_URL.startswith("https://"):
            problems.append("PUBLIC_API_URL must use https://")
        if "*" in self.frontend_origins:
            problems.append("FRONTEND_ORIGINS must not contain '*'")
        if not self.email_delays:
            problems.append("EMAIL_DELAYS_HOURS must list at least one delay")
        return problems


settings = Settings()
