"""How this service signs in to the broker. Shared by the API and the MQTT ingestor."""

from app.core.config import Settings


def broker_login(settings: Settings) -> dict[str, str] | None:
    if settings.mqtt_username is None or settings.mqtt_password_file is None:
        return None
    return {"username": settings.mqtt_username, "password": settings.mqtt_password_file.read_text().strip()}


def broker_tls(settings: Settings) -> dict[str, str] | None:
    return {"ca_certs": str(settings.mqtt_ca_file)} if settings.mqtt_ca_file else None
