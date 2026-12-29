"""Alerts that tell people when to water a plot, and for how long.

The MQTT ingestor runs this, so it must not depend on the web layer. Nothing is sent to a pump from here: a sensor can
be wrong without anybody noticing, so a person looks at the soil and decides.
"""

from collections import defaultdict
from datetime import datetime, timedelta
import enum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timezones import resolve_tz
from app.domains.alerts.models import AlertEvent, AlertSeverity, AlertState
from app.domains.operations.relay_reports import ensure_utc, thai_moment
from app.domains.registry.models import Device, DeviceKind, DeviceStatus, Farm, FarmStatus, GrowthStage, Plot
from app.domains.telemetry.forecast import Advice
from app.domains.telemetry.schemas import SoilMoistureForecast, WateringPlanItem
from app.domains.telemetry.service import soil_moisture_forecasts
from app.domains.telemetry.watering import STAGE_NAMES

# Nobody waters at night on a message, and the advice will still be there in the morning.
FROM_HOUR, UNTIL_HOUR = 5, 18  # local time
# One low value is not enough to send somebody to the orchard.
STEADY_HOURS = 3
# Moisture that swings around the limit must not open and close the alert all the time.
CLEAR_ABOVE = 0.5
# A person who closed the alert, while the soil is still dry, hears of it again after this time.
AGAIN_AFTER = timedelta(days=2)


class WateringNotice(str, enum.Enum):
    WATER_NOW = "WATER_NOW"
    FIRST_WATERING = "FIRST_WATERING"
    LOOK_AT_LEAVES = "LOOK_AT_LEAVES"
    LOOK_FOR_BUDS = "LOOK_FOR_BUDS"
    CHECK_READING = "CHECK_READING"


# These ask for a look at the tree. Telling it once is enough, and the page goes on saying so.
REMINDERS = (WateringNotice.LOOK_AT_LEAVES, WateringNotice.LOOK_FOR_BUDS)
BY_MOISTURE = {
    Advice.WATER_NOW, Advice.WATER_BY_TOMORROW, Advice.CHECK_TOMORROW, Advice.NOT_YET, Advice.SOIL_WET,
}


def _advises(sensor: SoilMoistureForecast, *advice: Advice) -> bool:
    return sensor.advice in {item.value for item in advice}


def _is_steady(sensor: SoilMoistureForecast) -> bool:
    return all(point.value < sensor.water_below_today for point in sensor.measured[-STEADY_HOURS:])


def notices_for(sensors: list[SoilMoistureForecast]) -> dict[WateringNotice, list[SoilMoistureForecast]]:
    """What the sensors of one plot have to say, and which of them say it."""
    found = {}
    doubtful = [sensor for sensor in sensors if _advises(sensor, Advice.CHECK_READING)]
    if doubtful:
        found[WateringNotice.CHECK_READING] = doubtful
    usable = _usable(sensors)
    short = [sensor for sensor in usable if _advises(sensor, Advice.WATER_NOW) and _is_steady(sensor)]
    if short and 2 * len(short) >= len(usable):
        found[WateringNotice.WATER_NOW] = short
    first = [sensor for sensor in usable if _advises(sensor, Advice.FIRST_WATERING)]
    # One sensor that got wet is enough to know that the watering has been given.
    if first and len(first) == len(usable):
        found[WateringNotice.FIRST_WATERING] = first
    for notice in REMINDERS:
        those = [sensor for sensor in usable if _advises(sensor, Advice(notice.value))]
        if those and 2 * len(those) >= len(usable):
            found[notice] = those
    return found


def _usable(sensors: list[SoilMoistureForecast]) -> list[SoilMoistureForecast]:
    """Sensors with a value of today that can be believed."""
    return [
        sensor for sensor in sensors
        if sensor.current is not None and not _advises(sensor, Advice.CHECK_SENSOR, Advice.CHECK_READING)
    ]


def _is_over(notice: WateringNotice, sensors: list[SoilMoistureForecast]) -> bool:
    """Whether there is no reason any more. Sensors that are silent or in doubt end nothing."""
    usable = _usable(sensors)
    if notice is WateringNotice.CHECK_READING:
        return bool(usable) and not any(_advises(sensor, Advice.CHECK_READING) for sensor in sensors)
    if notice is WateringNotice.WATER_NOW:
        # The newest hour is enough here: after a watering nobody should wait for the alert to go.
        short = [
            sensor for sensor in usable
            if (sensor.advice is None or _advises(sensor, *BY_MOISTURE))
            and sensor.current < sensor.water_below_today + CLEAR_ABOVE
        ]
        return bool(usable) and 2 * len(short) < len(usable)
    return bool(usable) and notice not in notices_for(sensors)


def _minutes(value: float) -> str:
    return f"{max(1, round(value)):,} นาที" if value < 120 else f"{value / 60:.1f} ชั่วโมง".replace(".0 ", " ")


def _litres(value: float) -> str:
    return f"{round(value):,} ลิตร"


def how_long(plan: WateringPlanItem | None, stage: GrowthStage | None) -> str:
    """How long to open the water, from the emitters and the stage that are set for the plot."""
    if plan and plan.should_take_minutes and plan.should_take_minutes <= 24 * 60:
        in_stage = f"ระยะ{STAGE_NAMES[stage]} " if stage else ""
        every = "ทุกวัน" if plan.every_days == 1 else f"ทุก {plan.every_days} วัน"
        return (
            f"{in_stage}ถ้าให้น้ำ{every} ควรเปิดครั้งละราว {_minutes(plan.should_take_minutes)} "
            f"(ราว {_litres(plan.give_litres_a_day * plan.every_days)}ต่อต้น)"
        )
    if plan and plan.litres:
        return f"ถ้าเปิด {plan.minutes} นาทีตามที่ตั้งไว้ ต้นหนึ่งจะได้น้ำราว {_litres(plan.litres)}"
    return "ถ้ากรอกหัวจ่ายน้ำ ความกว้างของพุ่มใบ และรอบให้น้ำที่หน้าสวนและแปลง ระบบจะบอกได้ว่าควรเปิดกี่นาที"


def _first_watering(plan: WateringPlanItem | None) -> str:
    if plan is None or plan.first_litres_low is None:
        return ""
    amount = f"{plan.first_litres_low:.0f}-{plan.first_litres_high:.0f} ลิตรต่อต้น"
    if plan.first_minutes_low is None or plan.first_minutes_high > 24 * 60:
        return f"ให้น้ำครั้งเดียวราว {amount}"
    low, high = _minutes(plan.first_minutes_low), _minutes(plan.first_minutes_high)
    return f"ให้น้ำครั้งเดียวราว {amount} โดยเปิดราว {low} ถึง {high}"


def _write(
    notice: WateringNotice, plot: Plot, saying: list[SoilMoistureForecast], usable: int, now: datetime
) -> tuple[str, str]:
    sensor = min(saying, key=lambda item: item.current)
    days = (now - sensor.stage_days_from).days if sensor.stage_days_from else 0
    if notice is WateringNotice.WATER_NOW:
        air = " (เตือนเร็วขึ้นเพราะอากาศแห้ง)" if sensor.water_below_today > sensor.water_below else ""
        others = f" แต่เซนเซอร์อีก {usable - len(saying)} ตัวในแปลงยังไม่ต่ำกว่าเกณฑ์" if usable > len(saying) else ""
        return f"ถึงเวลาให้น้ำแปลง {plot.name}", (
            f"{sensor.display_name}: ความชื้นดิน {sensor.current:.1f}% ต่ำกว่าเกณฑ์ {sensor.water_below_today:g}%{air}{others} "
            f"{how_long(sensor.watering, plot.growth_stage)} ตรวจดินจริงก่อนเปิดน้ำ ระบบไม่ได้สั่งปั๊มให้"
        )
    if notice is WateringNotice.FIRST_WATERING:
        return f"ให้น้ำครั้งแรกหลังกักโศกที่แปลง {plot.name}", (
            f"{_first_watering(sensor.watering)} แล้วงดน้ำต่ออีก 4-5 วันเพื่อดูตาดอกใต้ท้องกิ่ง "
            "ปริมาณนี้สำหรับต้นที่ให้ผลผลิตแล้ว ต้นเล็กให้น้อยลง ระบบไม่ได้สั่งปั๊มให้"
        )
    if notice is WateringNotice.LOOK_AT_LEAVES:
        return f"แปลง {plot.name} กักโศกมา {days} วันแล้ว", (
            "ดูใบที่ปลายกิ่งช่วง 10:00 และ 14:30 น. ถ้าใบตกแล้ว ให้เปลี่ยนระยะของต้นเป็น “ชักนำตาดอก” "
            "ระบบจะบอกปริมาณน้ำครั้งแรก ถ้าปล่อยให้แห้งนานเกินไป ต้นอาจโทรมและออกดอกน้อยลง"
        )
    if notice is WateringNotice.LOOK_FOR_BUDS:
        return f"ดูตาดอกที่แปลง {plot.name}", (
            f"ให้น้ำครั้งแรกมาแล้ว {days} วัน ดูใต้ท้องกิ่งว่ามีตาดอกหรือไม่ ถ้ามี ให้น้ำทีละน้อยแต่สม่ำเสมอ "
            "และเปลี่ยนระยะของต้นเป็น “ดอกกำลังพัฒนา” ถ้ายังไม่มี ให้เปลี่ยนกลับเป็น “กักโศก”"
        )
    return f"ค่าความชื้นดินของ {sensor.display_name} ผิดปกติ", (
        f"แปลง {plot.name}: ค่าล่าสุด {sensor.current:.1f}% เปลี่ยนเร็วเกินกว่าที่ดินจะแห้งได้ หรือไม่ขยับเลยมา 2 วัน "
        "ระบบจึงหยุดแนะนำเรื่องน้ำจากเซนเซอร์ตัวนี้ ตรวจว่าหัววัดยังฝังแน่นในดินและสายไม่หลุด"
    )


def _why_over(notice: WateringNotice, event: AlertEvent, sensors: list[SoilMoistureForecast], tz) -> str:
    opened = ensure_utc(event.created_at)
    usable = _usable(sensors)
    if notice is WateringNotice.CHECK_READING:
        return "ค่าจากเซนเซอร์กลับมาปกติแล้ว"
    if any(sensor.growth_stage_since and sensor.growth_stage_since > opened for sensor in usable):
        return "เปลี่ยนระยะของต้นแล้ว"
    wetted = max((sensor.last_wetting_at for sensor in usable if sensor.last_wetting_at), default=None)
    # The time of a wetting is the beginning of its hour.
    if wetted and wetted > opened - timedelta(hours=1):
        return f"ดินเปียกแล้วเมื่อ {thai_moment(wetted, tz)}"
    if notice is WateringNotice.WATER_NOW:
        return f"ความชื้นดิน {min(sensor.current for sensor in usable):.1f}% ไม่ต่ำกว่าเกณฑ์แล้ว"
    return "คำแนะนำของแปลงเปลี่ยนไปแล้ว"


def _said_already(notice: WateringNotice, last: AlertEvent | None, sensors: list[SoilMoistureForecast], now: datetime) -> bool:
    """Whether the newest alert of this kind still covers what the sensors say now."""
    if last is None:
        return False
    opened = ensure_utc(last.created_at)
    changes = [at for sensor in sensors for at in (sensor.last_wetting_at, sensor.growth_stage_since) if at]
    if any(at > opened for at in changes):
        return False
    return notice in REMINDERS or now - opened < AGAIN_AFTER


async def farms_to_advise(db: AsyncSession) -> list[UUID]:
    return list(await db.scalars(
        select(Farm.id).join(Device, Device.farm_id == Farm.id).where(
            Farm.status == FarmStatus.ACTIVE, Device.kind == DeviceKind.SOIL_SENSOR, Device.status == DeviceStatus.ACTIVE,
        ).distinct()
    ))


async def report_watering(db: AsyncSession, farm_id: UUID, now: datetime) -> list[AlertEvent]:
    """Open and close the watering alerts of a farm, at most one of each kind per plot. The caller commits."""
    farm = await db.get(Farm, farm_id)
    tz = resolve_tz(farm.timezone)
    sensors_of: dict[UUID | None, list[SoilMoistureForecast]] = defaultdict(list)
    for sensor in await soil_moisture_forecasts(db, farm, now):
        sensors_of[sensor.plot_id].append(sensor)
    unresolved = list(await db.scalars(
        select(AlertEvent).where(
            AlertEvent.farm_id == farm_id, AlertEvent.watering_notice.is_not(None),
            AlertEvent.state.in_([AlertState.OPEN, AlertState.ACKNOWLEDGED]),
        )
    ))

    changed: list[AlertEvent] = []
    still_open: set[tuple[UUID | None, str]] = set()
    for event in unresolved:
        notice, sensors = WateringNotice(event.watering_notice), sensors_of.get(event.plot_id, [])
        if sensors and not _is_over(notice, sensors):
            still_open.add((event.plot_id, event.watering_notice))
            continue
        event.state = AlertState.RESOLVED
        event.resolved_at = event.updated_at = now
        event.resolve_reason = _why_over(notice, event, sensors, tz) if sensors else "ไม่มีเซนเซอร์ที่ใช้งานในแปลงนี้แล้ว"
        changed.append(event)

    if not FROM_HOUR <= now.astimezone(tz).hour < UNTIL_HOUR:
        return changed
    for plot in await db.scalars(select(Plot).where(Plot.farm_id == farm_id, Plot.active.is_(True))):
        sensors = sensors_of.get(plot.id, [])
        for notice, saying in notices_for(sensors).items():
            if (plot.id, notice.value) in still_open:
                continue
            last = await db.scalar(
                select(AlertEvent).where(AlertEvent.plot_id == plot.id, AlertEvent.watering_notice == notice.value)
                .order_by(AlertEvent.created_at.desc()).limit(1)
            )
            if _said_already(notice, last, sensors, now):
                continue
            title, message = _write(notice, plot, saying, len(_usable(sensors)), now)
            lowest = min(saying, key=lambda item: item.current)
            event = AlertEvent(
                tenant_id=farm.tenant_id,
                farm_id=farm_id,
                plot_id=plot.id,
                source_device_id=lowest.sensor_id,
                watering_notice=notice.value,
                severity=AlertSeverity.INFO if notice in REMINDERS else AlertSeverity.WARNING,
                state=AlertState.OPEN,
                triggered_value=lowest.current,
                title=title[:200],
                message=message,
                created_at=now,
            )
            db.add(event)
            changed.append(event)
    return changed
