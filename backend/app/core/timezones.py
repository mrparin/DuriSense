from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def resolve_tz(tz_name: str | None) -> tzinfo:
    name = tz_name or "Asia/Bangkok"
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):  # ValueError and OSError: names that are not zone files.
        if name == "Asia/Bangkok":
            return timezone(timedelta(hours=7), name="Asia/Bangkok")
        return timezone.utc


def utc_offset_seconds(tz: tzinfo, at: datetime) -> int:
    """How far the local clock is ahead of UTC at this moment."""
    return int(at.astimezone(tz).utcoffset().total_seconds())
