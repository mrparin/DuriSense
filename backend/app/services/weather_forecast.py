import asyncio
import logging

from app.core.config import Settings
from app.db.session import SessionLocal
from app.domains.identity.service import now_utc
from app.domains.weather import sources
from app.domains.weather.service import refresh_forecasts
from app.domains.weather.warnings import warn_farms
from app.services.tmd_watch import watch_tmd

logger = logging.getLogger("durisense-weather")

# A farm with a new address gets its forecast within this time.
POLL_SECONDS = 120


async def weather_worker(settings: Settings) -> None:
    retry_at = {}
    while True:
        try:
            async with SessionLocal() as db:
                await refresh_forecasts(db, settings, now_utc(), retry_at, sources.http_client)
                await warn_farms(db, now_utc())
                await watch_tmd(db, settings, now_utc())
        except Exception:
            # One failed round, such as a database restart, must not end all forecasts until the next deployment.
            logger.exception("Forecast round failed")
        await asyncio.sleep(POLL_SECONDS)
