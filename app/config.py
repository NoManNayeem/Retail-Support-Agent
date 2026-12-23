import os
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit, urlunsplit


def app_url(owner_url: str, password: str) -> str:
    """Same database, but logged in as the restricted role."""
    u = urlsplit(owner_url)
    return urlunsplit(u._replace(netloc=f"support_login:{quote(password, safe='')}@{u.netloc.rsplit('@', 1)[1]}"))


def env(k, d=""):
    return os.environ.get(k, d)


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: app_url(env("DATABASE_URL"), env("APP_DB_PASSWORD")))
    payments_url: str = field(default_factory=lambda: env("PAYMENTS_URL", "http://localhost:9000"))
    session_secret: str = field(default_factory=lambda: env("SESSION_SECRET"))
    staff_users: str = field(default_factory=lambda: env("STAFF_USERS"))
    cookie_secure: bool = field(default_factory=lambda: env("COOKIE_SECURE", "1") == "1")
    webhook_secret: str = field(default_factory=lambda: env("WEBHOOK_SECRET"))  # empty = unsigned demo mode
    auto_limit_bdt: int = 2000
    order_wait_s: float = field(default_factory=lambda: float(env("ORDER_WAIT_S", "3")))
    earlier_wait_s: float = 12.0
    event_lease_s: int = 30
    payment_timeout_s: float = field(default_factory=lambda: float(env("PAYMENT_TIMEOUT_S", "5")))
    refund_lease_s: int = field(default_factory=lambda: int(env("REFUND_LEASE_S", "20")))  # > check + pay timeouts
    refund_max_attempts: int = 8
    refund_backoff_s: float = field(default_factory=lambda: float(env("REFUND_BACKOFF_S", "1")))
    max_text: int = 2000
    per_minute: int = field(default_factory=lambda: int(env("PER_CUSTOMER_PER_MINUTE", "30")))
    daily_llm_usd: float = field(default_factory=lambda: float(env("DAILY_LLM_USD_PER_BRAND", "3")))
    alert_webhook: str = field(default_factory=lambda: env("ALERT_WEBHOOK_URL"))  # Slack-style {"text": ...}; empty = page only
    keep_awake: list[str] = field(default_factory=lambda: [u for u in env("KEEP_AWAKE").split(",") if u])
    llm_budget_s: float = field(default_factory=lambda: float(env("LLM_BUDGET_S", "14")))


settings = Settings()
