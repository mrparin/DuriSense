"""SQL pieces that let the database pick and average sensor readings.

A farm that reports all day stores millions of readings a week, so they must never be loaded one by one.
Everything here runs on PostgreSQL and on SQLite, which the tests use.
"""
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import datetime, timedelta, timezone
import math
from typing import TypeVar
from uuid import UUID

from sqlalchemy import (
    BigInteger, ColumnElement, Integer, ScalarSelect, Select, Subquery, and_, case, cast, extract, func,
    literal_column, or_, select, union_all,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.domains.registry.models import Device, DeviceKind
from app.domains.telemetry.derived import PAIR_SECONDS
from app.domains.telemetry.models import (
    NORMAL_QUALITIES, SUMMARY_SECONDS, UNTRUSTED_QUALITIES, DeviceHealthHistory, ReadingSummary, SensorReading,
)

Found = TypeVar("Found")
# How far back to look first for what a device sent last.
RECENT = timedelta(days=28)


class TooManyReadingsError(Exception):
    """The request asks for more single readings than one answer or file can hold."""


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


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


def period_start(summed: Subquery, seconds: int, utc_offset: int = 0) -> ColumnElement[int]:
    """Epoch second at which the period of a row begins; seconds is a multiple of SUMMARY_SECONDS.

    With the offset of the local clock, a period of one day runs from midnight to midnight there.
    """
    # The numbers are inlined so that SELECT and GROUP BY hold the same expression.
    length, offset = literal_column(str(int(seconds))), literal_column(str(int(utc_offset)))
    return summed.c.bucket - (summed.c.bucket + offset) % length


async def measured_together(
    db: AsyncSession, summed: Subquery, metric_keys: Sequence[str]
) -> list[tuple[int, tuple[float, ...], UUID]]:
    """These readings of each station per five minutes, oldest first, where it has them all, for calculated values.

    Calculated values do not follow the readings in a straight line, so they are calculated first and averaged afterwards.
    """
    def average(metric_key: str):
        of_metric = summed.c.metric_key == metric_key
        count = func.sum(case((of_metric, summed.c.used_count), else_=0))
        return func.sum(case((of_metric, summed.c.used_total))) / func.nullif(count, 0)

    averages = [average(key) for key in metric_keys]
    start = period_start(summed, PAIR_SECONDS)
    rows = await db.execute(
        select(start, summed.c.station_id, *averages)
        .where(summed.c.metric_key.in_(metric_keys), summed.c.used_count > 0)
        .group_by(summed.c.station_id, start)
        .having(*(value.is_not(None) for value in averages))
        .order_by(start, func.min(summed.c.first_at), summed.c.station_id)
    )
    return [(int(at), tuple(map(float, values)), station_id) for at, station_id, *values in rows]


async def hourly_soil_moisture(
    db: AsyncSession, farm_id: UUID, sensor_ids: Sequence[UUID], start: datetime, end: datetime
) -> dict[UUID, dict[int, float]]:
    """Average of the usable soil moisture of each sensor per hour, by the number of the hour since 1970."""
    found: dict[UUID, dict[int, float]] = defaultdict(dict)
    if not sensor_ids:
        return found
    summed = summed_readings(start, end, lambda table: [
        table.farm_id == farm_id, table.metric_key == "soil_moisture", table.sensor_id.in_(list(sensor_ids)),
    ])
    hour = period_start(summed, 3600)
    rows = await db.execute(
        select(summed.c.sensor_id, hour, func.sum(summed.c.used_total) / func.sum(summed.c.used_count))
        .where(summed.c.used_count > 0)
        .group_by(summed.c.sensor_id, hour)
    )
    for sensor_id, begin, level in rows:
        found[sensor_id][int(begin) // 3600] = float(level)
    return found


async def station_spans(
    db: AsyncSession, summed: Subquery, station_ids: Sequence[UUID], seconds: int
) -> dict[UUID, list[tuple[datetime, datetime]]]:
    """First and last reading of each station per period of this length (a multiple of SUMMARY_SECONDS).

    Two readings within one period are always closer together than its length, so a silence of at least that
    long can only lie between two spans.
    """
    spans: dict[UUID, list[tuple[datetime, datetime]]] = defaultdict(list)
    if not station_ids:
        return spans
    start = period_start(summed, seconds)
    rows = await db.execute(
        select(summed.c.station_id, func.min(summed.c.first_at), func.max(summed.c.last_at))
        .where(summed.c.station_id.in_(list(station_ids)))
        .group_by(summed.c.station_id, start)
        .order_by(summed.c.station_id, start)
    )
    for station_id, first, last in rows:
        spans[station_id].append((as_utc(first), as_utc(last)))
    return spans


def _newest_reading_at(device_column: str, since: datetime | None) -> ScalarSelect[datetime | None]:
    """Looks at the last summary of a device only, so a device with many readings costs no more."""
    def in_range(row) -> list[ColumnElement[bool]]:
        return [] if since is None else [row.bucket >= math.floor(since.timestamp())]

    summary, any_summary = aliased(ReadingSummary), aliased(ReadingSummary)
    last_bucket = (
        select(func.max(any_summary.bucket)).where(getattr(any_summary, device_column) == Device.id, *in_range(any_summary))
        .correlate(Device).scalar_subquery()
    )
    return (
        select(func.max(summary.last_at))
        .where(getattr(summary, device_column) == Device.id, summary.bucket == last_bucket, *in_range(summary))
        .correlate(Device).scalar_subquery()
    )


async def _recent_first(
    find: Callable[[Sequence[UUID], datetime | None], Awaitable[dict[UUID, Found]]], device_ids: Sequence[UUID]
) -> dict[UUID, Found]:
    """Most devices sent something lately. Only for the others are the older parts of the table opened as well."""
    found = await find(device_ids, datetime.now(timezone.utc) - RECENT)
    silent = [device_id for device_id in device_ids if device_id not in found]
    return {**found, **await find(silent, None)} if silent else found


async def last_reading_times(db: AsyncSession, device_ids: Sequence[UUID]) -> dict[UUID, datetime]:
    """When each device last measured something. Devices that never did are left out.

    For a station this includes the readings of soil sensors that it passed on.
    """
    async def find(ids: Sequence[UUID], since: datetime | None) -> dict[UUID, datetime]:
        newest = case(
            (Device.kind == DeviceKind.SOIL_SENSOR, _newest_reading_at("sensor_id", since)),
            else_=_newest_reading_at("station_id", since),
        )
        rows = await db.execute(select(Device.id, newest).where(Device.id.in_(list(ids))))
        return {device_id: as_utc(at) for device_id, at in rows if at is not None}

    return await _recent_first(find, device_ids) if device_ids else {}


async def latest_health(db: AsyncSession, station_ids: Sequence[UUID]) -> dict[UUID, DeviceHealthHistory]:
    """The last battery and signal report of each station."""
    report = DeviceHealthHistory

    async def find_times(ids: Sequence[UUID], since: datetime | None) -> dict[UUID, tuple[UUID, datetime]]:
        newest_at = (
            select(func.max(report.recorded_at)).where(
                report.tenant_id == Device.tenant_id, report.station_id == Device.id,
                *([] if since is None else [report.recorded_at >= since]),
            )
            .correlate(Device).scalar_subquery()
        )
        rows = await db.execute(select(Device.id, Device.tenant_id, newest_at).where(Device.id.in_(list(ids))))
        return {station_id: (tenant_id, at) for station_id, tenant_id, at in rows if at is not None}

    found = await _recent_first(find_times, station_ids) if station_ids else {}
    if not found:
        return {}
    # With the times known, only the parts of the table that hold these reports are opened.
    rows = await db.scalars(select(report).where(or_(*(
        and_(report.tenant_id == tenant_id, report.station_id == station_id, report.recorded_at == at)
        for station_id, (tenant_id, at) in found.items()
    ))).order_by(report.id))
    return {row.station_id: row for row in rows}


async def last_heard_times(db: AsyncSession, device_ids: Sequence[UUID]) -> dict[UUID, datetime]:
    """When each device last measured something or reported its battery and signal. Devices that never did are left out."""
    heard = await last_reading_times(db, device_ids)
    for device_id, health in (await latest_health(db, device_ids)).items():
        reported = as_utc(health.recorded_at)
        heard[device_id] = max(reported, heard.get(device_id, reported))
    return heard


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
        select(func.min(first.metric_key)).where(*of_device(first, Device.id), first.observed_at >= since)
        .correlate(Device).scalar_subquery().label("metric_key"),
    ).where(Device.id.in_(list(device_ids))).cte("device_metrics", recursive=True)
    keys = keys.union_all(
        select(
            keys.c.device_id,
            select(func.min(following.metric_key))
            .where(
                *of_device(following, keys.c.device_id), following.metric_key > keys.c.metric_key,
                following.observed_at >= since,
            )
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
        .join(SensorReading, and_(
            keys.c.metric_key.is_not(None), SensorReading.id == newest_id, SensorReading.observed_at >= since,
        ))
        .order_by(keys.c.device_id, keys.c.metric_key)
    )
    found: dict[UUID, list[SensorReading]] = {}
    for device_id, reading in rows:
        found.setdefault(device_id, []).append(reading)
    return found
