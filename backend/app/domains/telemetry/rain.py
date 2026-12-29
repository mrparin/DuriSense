"""Rain that fell in a period, worked out from the running total of a rain gauge.

A station sends how much its gauge has counted since it was new, so rain is what the total has grown by, never an
average. It is calculated whenever it is asked for: a message that arrives late or twice then changes nothing else.
"""
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
import math
from statistics import fmean
from uuid import UUID

from sqlalchemy import case, func, literal_column, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.domains.registry.models import Farm
from app.domains.telemetry.models import SUMMARY_SECONDS, ReadingSummary
from app.domains.telemetry.queries import period_start

RAIN_COUNTER = "rain_accumulation"  # what the station sends
RAINFALL = "rainfall_mm"  # what follows from it

# A total that grows faster than any rain means another gauge, or one whose memory was changed.
MOST_PER_SUMMARY = 25.0  # mm in five minutes
MOST_AT_ONCE = 600.0  # mm, however long the station was silent
# After a silence of this length it is known how much rain fell, but not when.
SILENCE_SECONDS = 1800


@dataclass(frozen=True)
class StationRain:
    """Rain at one station while it stood in one plot, in the period that begins at this epoch second."""

    station_id: UUID
    plot_id: UUID | None
    start: int
    mm: float
    late_mm: float  # part of mm that fell at some time during a silence of the station
    restarted: bool  # the total began anew, so some rain may be missing
    readings: int


@dataclass(frozen=True)
class Rain:
    mm: float
    late_mm: float
    restarted: bool

    @property
    def quality(self) -> str:
        return "rain_incomplete" if self.restarted else "rain_late" if self.late_mm > 0 else "valid"


async def rain_at_stations(
    db: AsyncSession, farm: Farm, start: datetime, end: datetime, seconds: int, utc_offset: int = 0,
    station_id: UUID | None = None,
) -> list[StationRain]:
    """Rain per station and period, oldest first. A period in which a station said nothing about rain is missing.

    Start and end count in whole five minutes, and seconds is a multiple of that.
    """
    first = math.floor(start.timestamp() / SUMMARY_SECONDS) * SUMMARY_SECONDS
    last = math.ceil(end.timestamp() / SUMMARY_SECONDS) * SUMMARY_SECONDS

    def of_gauges(table) -> tuple:
        return (
            table.farm_id == farm.id, table.metric_key == RAIN_COUNTER, table.used_count > 0,
            *((table.station_id == station_id,) if station_id else ()),
        )

    columns = (
        ReadingSummary.station_id, ReadingSummary.plot_id, ReadingSummary.bucket, ReadingSummary.used_low,
        ReadingSummary.used_high, ReadingSummary.used_count,
    )
    in_period = select(*columns).where(
        *of_gauges(ReadingSummary), ReadingSummary.bucket >= first, ReadingSummary.bucket < last
    ).cte("in_period")
    # The total before the period, however old, is what the first one in it is compared with.
    earlier = aliased(ReadingSummary)
    reporting = select(in_period.c.station_id).distinct().subquery("reporting")
    known_before = select(
        reporting.c.station_id,
        select(func.max(earlier.bucket))
        .where(*of_gauges(earlier), earlier.station_id == reporting.c.station_id, earlier.bucket < first)
        .correlate(reporting).scalar_subquery().label("bucket"),
    ).cte("known_before")
    summaries = union_all(
        select(in_period),
        select(*columns).where(
            *of_gauges(ReadingSummary), ReadingSummary.station_id == known_before.c.station_id,
            ReadingSummary.bucket == known_before.c.bucket,
        ),
    ).subquery("summaries").c
    low, high = func.min(summaries.used_low), func.max(summaries.used_high)
    in_order = {"partition_by": summaries.station_id, "order_by": (summaries.bucket, high)}
    totals = (
        select(
            summaries.station_id, summaries.plot_id, summaries.bucket,
            low.label("low"), high.label("high"), func.sum(summaries.used_count).label("readings"),
            func.lag(high).over(**in_order).label("before"),
            func.lag(summaries.bucket).over(**in_order).label("bucket_before"),
        )
        .group_by(summaries.station_id, summaries.plot_id, summaries.bucket)
        .subquery("rain_totals")
    )
    row = totals.c
    # Below the total before it, only what was counted after the new beginning is known.
    grown = case((row.high < row.before, row.high - row.low), else_=row.high - row.before)
    elapsed = row.bucket - row.bucket_before + SUMMARY_SECONDS
    impossible = or_(grown > MOST_AT_ONCE, grown * SUMMARY_SECONDS > MOST_PER_SUMMARY * elapsed)
    fallen = case((or_(row.before.is_(None), impossible), literal_column("0.0")), else_=grown)
    after_silence = row.bucket - row.bucket_before > SILENCE_SECONDS
    restarted = case((or_(row.low < row.before, impossible), 1), else_=0)

    period = period_start(totals, seconds, utc_offset)
    rows = await db.execute(
        select(
            row.station_id, row.plot_id, period, func.sum(fallen), func.sum(case((after_silence, fallen), else_=0.0)),
            func.max(restarted), func.sum(row.readings),
        )
        .where(row.bucket >= first)
        .group_by(row.station_id, row.plot_id, period)
        .order_by(period, row.station_id)
    )
    return [
        StationRain(station, plot, int(begin), float(mm), float(late_mm), bool(anew), int(readings))
        for station, plot, begin, mm, late_mm, anew, readings in rows
    ]


def rain_per_period(rows: Iterable[StationRain]) -> dict[int, Rain]:
    """The rain of the whole group per period. Several gauges measure the same rain, so they are averaged, not added."""
    at_station: dict[int, dict[UUID, list[StationRain]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        at_station[row.start][row.station_id].append(row)
    found: dict[int, Rain] = {}
    for start, stations in sorted(at_station.items()):
        amounts = [
            (sum(row.mm for row in parts), sum(row.late_mm for row in parts), any(row.restarted for row in parts))
            for parts in stations.values()
        ]
        # What one gauge could not report in time, the others have already counted in an earlier period.
        in_time = [amount for amount in amounts if not amount[1]] or amounts
        mm, late_mm, restarted = zip(*in_time)
        found[start] = Rain(round(fmean(mm), 2), round(fmean(late_mm), 2), any(restarted))
    return found


def total_rain(periods: dict[int, Rain]) -> Rain | None:
    """None when no gauge reported in any of the periods."""
    if not periods:
        return None
    return Rain(
        round(sum(rain.mm for rain in periods.values()), 2),
        round(sum(rain.late_mm for rain in periods.values()), 2),
        any(rain.restarted for rain in periods.values()),
    )
