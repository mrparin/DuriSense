from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DURISENSE_", env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "postgresql+asyncpg://durisense:change-me@db:5432/durisense"
    allowed_origins: list[str] = [
        "http://127.0.0.1:3000",
        "http://localhost:3000",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
    ]
    allowed_hosts: list[str] = ["127.0.0.1", "localhost", "api", "testserver"]
    cookie_secure: bool = True
    expose_dev_tokens: bool = False
    secret_key: str = Field(default="development-only-secret-change-before-production", min_length=32)
    session_minutes: int = 480
    verification_minutes: int = 1440
    reset_minutes: int = 30
    mqtt_host: str = "mosquitto"
    mqtt_port: int = 8884
    mqtt_username: str | None = None
    mqtt_password_file: Path | None = None
    mqtt_ca_file: Path | None = None
    # Where weather stations connect; shown when a password is created for one.
    mqtt_public_host: str = "localhost"
    mqtt_public_port: int = 8883
    public_app_url: str = "http://127.0.0.1:4173"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_starttls: bool = True
    email_poll_seconds: int = 10
    # Who hears about trouble with the system itself, such as failed backups. Empty: all administrators.
    operations_email: str | None = None
    # Shown on the pages about privacy and terms, for questions and requests about personal data.
    contact_email: str | None = None
    # Sign-in with Google. The button is only there when both are filled in.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    # The same for LINE.
    line_channel_id: str | None = None
    line_channel_secret: str | None = None
    # Forecasts for the sub-districts of the farms. Only the centre of a sub-district is sent to the weather services.
    weather_forecast: bool = False
    # Of the Thai Meteorological Department. Without it, forecasts come from Open-Meteo alone.
    tmd_token: str | None = None
    # Sign-in with a made-up account, for tests. Whoever opens the page can be anyone.
    social_simulated: bool = False
    login_attempts: int = 5
    lockout_minutes: int = 15
    # Before this day, readings of devices with the same code in different organisations could be mixed up.
    research_data_from: date = date(2026, 12, 26)
    admin_email: str | None = None
    admin_password: str | None = None
    admin_mfa_secret: str | None = None

    @property
    def cookie_path(self) -> str:
        """Other web sites under the same name do not get the session."""
        return urlsplit(self.public_app_url).path.rstrip("/") or "/"

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.environment == "production" and self.expose_dev_tokens:
            raise ValueError("development tokens cannot be exposed in production")
        # Both examples in this repository are public.
        if self.environment == "production" and self.secret_key.startswith(("development-only", "replace-with")):
            raise ValueError("production requires a unique secret key")
        if self.environment == "production" and not (self.smtp_host and self.smtp_from_email):
            raise ValueError("production requires SMTP host and sender")
        if self.environment == "production" and not (self.mqtt_username and self.mqtt_password_file and self.mqtt_ca_file):
            raise ValueError("production requires an MQTT account and the broker's CA certificate")
        if self.environment == "production" and self.social_simulated:
            raise ValueError("the simulated sign-in provider cannot run in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
