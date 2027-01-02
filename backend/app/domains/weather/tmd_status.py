"""Whether the token of the Thai Meteorological Department (TMD) still works.

Without it the forecasts go on with Open-Meteo alone, so nobody would notice from the pages.
"""

import base64
import enum
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings

from .models import TmdStatus
from .stored import utc

STATUS_ROW = 1
REFUSED_ERROR = "the token is refused (401)"
# Time to ask for a new token without hurry.
EXPIRES_SOON = timedelta(days=30)
# A single refusal can be a fault at TMD. After this it has been asked at least twice.
REFUSED_AFTER = timedelta(hours=1)
# Shorter troubles pass by themselves, and the last forecast is still shown until then.
FAILING_AFTER = timedelta(hours=24)


class TmdState(str, enum.Enum):
    OFF = "OFF"  # no forecasts here, or no token
    OK = "OK"
    EXPIRING = "EXPIRING"
    EXPIRED = "EXPIRED"
    REFUSED = "REFUSED"
    FAILING = "FAILING"


def expiry_of(token: str) -> datetime | None:
    """When the token says that it ends. Nothing is checked: only TMD can tell whether the token is real."""
    try:
        body = token.split(".")[1]
        return datetime.fromtimestamp(json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))["exp"], timezone.utc)
    except (IndexError, KeyError, TypeError, ValueError, OverflowError, OSError):
        return None


def tmd_state(status: TmdStatus | None, settings: Settings, now: datetime) -> TmdState:
    if not settings.weather_forecast or not settings.tmd_token:
        return TmdState.OFF
    expires_at = expiry_of(settings.tmd_token)
    if expires_at and expires_at <= now:
        return TmdState.EXPIRED
    if status and status.failing_since:
        failing_for = now - utc(status.failing_since)
        if status.last_error == REFUSED_ERROR and failing_for >= REFUSED_AFTER:
            return TmdState.REFUSED
        if failing_for >= FAILING_AFTER:
            return TmdState.FAILING
    return TmdState.EXPIRING if expires_at and expires_at - now <= EXPIRES_SOON else TmdState.OK


async def remember_tmd(db: AsyncSession, now: datetime, answered: bool, error: str | None) -> None:
    """What one round of questions brought. One good answer shows that the token works."""
    if not answered and error is None:
        return  # It was not asked.
    status = await db.get(TmdStatus, STATUS_ROW)
    if status is None:
        status = TmdStatus(id=STATUS_ROW)
        db.add(status)
    status.failing_since = None if answered else status.failing_since or now
    status.last_error = None if answered else error
    await db.commit()
