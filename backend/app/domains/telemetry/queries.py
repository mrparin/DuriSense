"""SQL pieces that let the database pick and average sensor readings.

A farm that reports all day stores millions of readings a week, so they must never be loaded one by one.
Everything here runs on PostgreSQL and on SQLite, which the tests use.
"""
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timezone
import math
from uuid import UUID

from sqlalchemy import (
    BigInteger, ColumnElement, Integer, Select, Subquery, and_, case, cast, extract, func, literal_column, select,
    union_all,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.domains.registry.models import Device
from app.domains.telemetry.models import (
    NORMAL_QUALITIES, SUMMARY_SECONDS, UNTRUSTED_QUALITIES, ReadingSummary, SensorReading,
)


class TooManyReadingsError(Exception):
    """The request asks for more single readings than one answer or file can hold."""


# The calibrated value if there is one.
reading_value = func.coalesce(SensorReading.normalized_value, SensorReading.raw_value)
# The same, or NULL when the reading must not be used in a calculation.
usable_value = case((SensorReading.quality.not_in(UNTRUSTED_QUALITIES), reading_value))


def _is(condition: ColumnElement[bool]) -> ColumnElement[int]:
    return case((condition, literal_column("1", Integer)), else_=literal_column("0", Integer))


_epoch = extract("epoch", SensorReading.observed_at)
# A single reading, written as the summary of one reading.
_single_reading = {
    "plot_id": SensorReading.plot_id,
    "station_id": SensorReading.station_id,
    "sensor_id": SensorReading.sensor_id,
    "metric_key": SensorReading.metric_key,
    "unit": SensorReading.unit,
    "bucket": cast(_epoch - _epoch % literal_column(str(SUMMARY_SECONDS)), BigInteger),
    "readings": literal_column("1", Integer),
    "normal_count": _is(and_(SensorReading.quality.in_(NORMAL_QUALITIES), reading_value.is_not(None))),
    "value_count": _is(reading_value.is_not(None)),
    "value_total": reading_value,
    "value_low": reading_value,
    "value_high": reading_value,
    "used_count": _is(usable_value.is_not(None)),
    "used_total": usable_value,
    "used_low": usable_value,
    "used_high": usable_value,
    "first_at": SensorReading.observed_at,
    "last_at": SensorReading.observed_at,
    "last_used_at": case((usable_value.is_not(None), SensorReading.observed_at)),
}

Conditions = Callable[[type[SensorReading] | type[ReadingSummary]], Iterable[ColumnElement[bool]]]


def summed_readings(start: datetime, end: datetime, conditions: Conditions) -> Subquery:
    """The readings from start to end (both included) as rows of ReadingSummary, to be summed up further.

    Whole five-minute periods come from the stored summaries. What sticks out at either end is taken from the
    readings themselves, so the result is the same as going through every reading. Conditions may only use
    columns that both tables have.
    """
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    first = math.ceil(start.timestamp() / SUMMARY_SECONDS) * SUMMARY_SECONDS
    last = math.floor(end.timestamp() / SUMMARY_SECONDS) * SUMMARY_SECONDS
    at = SensorReading.observed_at

    def single_readings(*period: ColumnElement[bool]) -> Select:
        columns = (column.label(name) for name, column in _single_reading.items())
        return select(*columns).where(*period, *conditions(SensorReading))

    if first >= last:
        return single_readings(at >= start, at <= end).subquery("summed_readings")
    return union_all(
        select(*(getattr(ReadingSummary, name) for name in _single_reading)).where(
            ReadingSummary.bucket >= first, ReadingSummary.bucket < last, *conditions(ReadingSummary)
        ),
        single_readings(at >= start, at < datetime.fromtimestamp(first, tz=timezone.utc)),
        single_readings(at >= datetime.fromtimestamp(last, tz=timezone.utc), at <= end),
    ).subquery("summed_readings")


def period_start(summed: Subquery, seconds: int) -> ColumnElement[int]:
    """Epoch second at which the UTC-aligned period of a row begins; seconds is a multiple of SUMMARY_SECONDS."""
    # The length is inlined so that SELECT and GROUP BY hold the same expression.
    return summed.c.bucket - summed.c.bucket % literal_column(str(int(seconds)))


async def latest_readings(
    db: AsyncSession, tenant_id: UUID, farm_id: UUID, device_ids: Sequence[UUID], since: datetime, *, weather: bool
) -> dict[UUID, list[SensorReading]]:
    """The newest reading of every metric of each device, sorted by metric.

    Looks each one up in an index. The metrics of a device are found the same way, by asking for the next
    metric name after the previous one, so the cost does not grow with the number of stored readings.
    """
    if not device_ids:
        return {}

    def of_device(row, device_id):
        in_farm = (row.tenant_id == tenant_id, row.farm_id == farm_id)
        if weather:
            # A station also passes on the readings of soil sensors; those carry a sensor_id.
            return (*in_farm, row.station_id == device_id, row.sensor_id.is_(None))
        return (*in_farm, row.sensor_id == device_id)

    first, following, newest = aliased(SensorReading), aliased(SensorReading), aliased(SensorReading)
    keys = select(
        Device.id.label("device_id"),
        select(func.min(first.metric_key)).where(*of_device(first, Device.id))
        .correlate(Device).scalar_subquery().label("metric_key"),
    ).where(Device.id.in_(list(device_ids))).cte("device_metrics", recursive=True)
    keys = keys.union_all(
        select(
            keys.c.device_id,
            select(func.min(following.metric_key))
            .where(*of_device(following, keys.c.device_id), following.metric_key > keys.c.metric_key)
            .correlate(keys).scalar_subquery(),
        ).where(keys.c.metric_key.is_not(None))
    )
    newest_id = (
        select(newest.id)
        .where(
            *of_device(newest, keys.c.device_id),
            newest.metric_key == keys.c.metric_key,
            newest.observed_at >= since,
            *((newest.publisher_type == "WEATHER_STATION",) if weather else ()),
        )
        .order_by(newest.observed_at.desc()).limit(1)
        .correlate(keys).scalar_subquery()
    )
    rows = await db.execute(
        select(keys.c.device_id, SensorReading)
        .join(SensorReading, and_(keys.c.metric_key.is_not(None), SensorReading.id == newest_id))
        .order_by(keys.c.device_id, keys.c.metric_key)
    )
    found: dict[UUID, list[SensorReading]] = {}
    for device_id, reading in rows:
        found.setdefault(device_id, []).append(reading)
    return found
