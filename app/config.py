from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables (or a .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Infrastructure
    database_url: str = "postgresql+asyncpg://paygate:paygate@db:5432/paygate"
    redis_url: str = "redis://redis:6379/0"

    # Public base URL of this gateway, e.g. https://pay.example.com (Daraja must reach it over HTTPS)
    public_base_url: str = "http://localhost:8010"
    # Secret path segment for the M-Pesa callback URL. Daraja does not sign callbacks,
    # so an unguessable URL is the first line of defence.
    callback_token: str = "change-me-to-a-long-random-string"

    # Daraja (M-Pesa) credentials. Defaults point at the public sandbox.
    daraja_env: str = "sandbox"  # "sandbox" or "production"
    daraja_consumer_key: str = ""
    daraja_consumer_secret: str = ""
    daraja_shortcode: str = "174379"
    daraja_passkey: str = ""

    # Behaviour
    default_rate_limit_per_min: int = 60
    reconcile_after_seconds: int = 120   # query M-Pesa for payments still pending after this long
    expire_after_seconds: int = 900      # give up and mark as expired after this long

    @property
    def daraja_base_url(self) -> str:
        return "https://api.safaricom.co.ke" if self.daraja_env == "production" else "https://sandbox.safaricom.co.ke"

    @property
    def callback_url(self) -> str:
        return f"{self.public_base_url.rstrip('/')}/callbacks/stk/{self.callback_token}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
