"""Watering by the system itself, for the plots where somebody has switched that on.

Only pumps of the simulator are ordered from here: no real relay board has been tried yet, so `only_simulated` is asked
again right before every order. The MQTT ingestor runs this, so it must not depend on the web layer.

A sensor can be wrong without anybody noticing. So every run has to prove itself: the device confirms that the pump went
on and off, and the soil gets wet afterwards. If not, the plot goes back to people, and they hear why.
"""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timezones import resolve_tz
from app.domains.alerts.models import AlertEvent, AlertSeverity, AlertState
from app.domains.operations.models import (
    AutoRunState, AutoWatering, RelayChannel, RelayCommand, RelayCommandState, RelaySchedule,
)
from app.domains.operations.relay_dispatch import IssuedRelayCommand, create_relay_command
from app.domains.operations.relay_reports import ensure_utc, thai_moment
from app.domains.operations.relay_stops import run_end
from app.domains.registry.models import Farm, Plot
from app.domains.registry.station_credentials import only_simulated
from app.domains.telemetry.forecast import WETTING_RISE, Advice
from app.domains.telemetry.schemas import SoilMoistureForecast

# Kinds of alerts, in the same column as those of watering_alerts.WateringNotice.
RUN_NOTICE, STOP_NOTICE = "AUTO_WATERING", "AUTO_STOPPED"

FRESH_WITHIN = timedelta(hours=2)
# With less than this behind it, nobody can say whether a sudden low value is the soil or the sensor.
NEEDED_HOURS = 3 * 24
# Stations tell the state of their relays about once a minute.
HEARD_WITHIN = timedelta(minutes=5)
# Water needs time to reach the sensor. The pump is left alone for as long, whoever opened it.
SOAK_TIME = timedelta(hours=6)
IN_PROGRESS = (AutoRunState.OPENING.value, AutoRunState.SOAKING.value)
UNRESOLVED = AlertEvent.state.in_([AlertState.OPEN, AlertState.ACKNOWLEDGED])


async def close_alerts(db: AsyncSession, plot_id: UUID, notice: str, reason: str, now: datetime) -> list[AlertEvent]:
    events = list(await db.scalars(
        select(AlertEvent).where(AlertEvent.plot_id == plot_id, AlertEvent.watering_notice == notice, UNRESOLVED)
    ))
    for event in events:
        event.state = AlertState.RESOLVED
        event.resolved_at = event.updated_at = now
        event.resolve_reason = reason
    return events


async def give_back(
    db: AsyncSession, auto: AutoWatering, reason: str, now: datetime,
    *, severity: AlertSeverity = AlertSeverity.WARNING, run_state: AutoRunState = AutoRunState.FAILED,
) -> list[AlertEvent]:
    """Leave the watering of the plot to people again, and tell them why."""
    auto.enabled = False
    auto.stop_reason = reason
    auto.stopped_at = now
    if auto.last_run_state in IN_PROGRESS:
        auto.last_run_state = run_state.value
    plot_name = await db.scalar(select(Plot.name).where(Plot.id == auto.plot_id))
    event = AlertEvent(
        tenant_id=auto.tenant_id,
        farm_id=auto.farm_id,
        plot_id=auto.plot_id,
        watering_notice=STOP_NOTICE,
        severity=severity,
        state=AlertState.OPEN,
        title=f"แปลง {plot_name} กลับเป็นคนสั่งให้น้ำ"[:200],
        message=(
            f"{reason} ระบบจึงหยุดสั่งปั๊มของแปลงนี้ และจะแจ้งเมื่อถึงเวลาให้น้ำแทน "
            "ตรวจที่สวนก่อนเปิดใช้อีกครั้งที่หน้าปั๊มน้ำและวาล์ว"
        ),
        created_at=now,
    )
    db.add(event)
    return [*await close_alerts(db, auto.plot_id, RUN_NOTICE, reason, now), event]


async def follow_runs(db: AsyncSession, now: datetime) -> list[AlertEvent]:
    """See whether the pumps did what they were told. The soil is looked at in `follow_soil`. The caller commits."""
    pump_stays_on = select(AlertEvent.id).where(
        AlertEvent.relay_channel_id == RelayCommand.channel_id, AlertEvent.created_at >= AutoWatering.last_run_at, UNRESOLVED,
    ).correlate(RelayCommand, AutoWatering).exists()
    rows = (await db.execute(
        select(AutoWatering, RelayCommand, RelayChannel.display_name, pump_stays_on)
        .join(RelayCommand, RelayCommand.id == AutoWatering.last_run_command_id)
        .join(RelayChannel, RelayChannel.id == RelayCommand.channel_id)
        .where(AutoWatering.enabled.is_(True), or_(AutoWatering.last_run_state.in_(IN_PROGRESS), pump_stays_on))
        .with_for_update(of=AutoWatering, skip_locked=True)
    )).all()
    changed: list[AlertEvent] = []
    for auto, command, pump, stays_on in rows:
        if stays_on:
            changed += await give_back(db, auto, f"อุปกรณ์ไม่ยืนยันว่า {pump} ปิดแล้ว", now)
            continue
        if auto.last_run_state == AutoRunState.OPENING.value and command.state != RelayCommandState.PENDING:
            if command.acknowledged_at is None:
                changed += await give_back(
                    db, auto, f"สั่งเปิด {pump} ไม่สำเร็จ สาเหตุ: {command.failure_reason or 'อุปกรณ์ไม่ยืนยันคำสั่ง'}", now,
                    severity=AlertSeverity.CRITICAL,
                )
                continue
            auto.last_run_state = AutoRunState.SOAKING.value
        # Whoever gives the pump another order during the run knows more than the system does.
        if now < (run_end(command) or now) and await db.scalar(
            select(RelayCommand.id).where(
                RelayCommand.channel_id == command.channel_id, RelayCommand.created_at > command.created_at,
            ).limit(1)
        ):
            changed += await give_back(
                db, auto, f"มีคนสั่ง {pump} เองระหว่างที่ระบบให้น้ำ", now,
                severity=AlertSeverity.INFO, run_state=AutoRunState.LEFT,
            )
    return changed


def _rise(sensor: SoilMoistureForecast, since: datetime) -> tuple[float, float] | None:
    """Moisture before the run and the highest since then. The hour in which it began counts as after."""
    hour = since.replace(minute=0, second=0, microsecond=0)
    before = [point.value for point in sensor.measured if ensure_utc(point.timestamp) < hour]
    after = [point.value for point in sensor.measured if ensure_utc(point.timestamp) >= hour]
    return (before[-1], max(after)) if before and after else None


async def follow_soil(
    db: AsyncSession, auto: AutoWatering, sensors: list[SoilMoistureForecast], now: datetime
) -> list[AlertEvent]:
    """After a run: whether the water has reached the soil."""
    command = await db.get(RelayCommand, auto.last_run_command_id) if auto.last_run_command_id else None
    if auto.last_run_state != AutoRunState.SOAKING.value or command is None:
        return []
    rises = [_rise(sensor, ensure_utc(auto.last_run_at)) for sensor in sensors if sensor.advice != Advice.CHECK_READING.value]
    before, after = max(filter(None, rises), key=lambda rise: rise[1] - rise[0], default=(0.0, 0.0))
    if after - before >= WETTING_RISE:
        auto.last_run_state = AutoRunState.WETTED.value
        auto.last_run_from_pct, auto.last_run_to_pct = round(before, 1), round(after, 1)
        return await close_alerts(
            db, auto.plot_id, RUN_NOTICE, f"ดินเปียกแล้ว ความชื้นเพิ่มจาก {before:.1f}% เป็น {after:.1f}%", now,
        )
    if now < (run_end(command) or now) + SOAK_TIME:
        return []
    return await give_back(
        db, auto, f"ให้น้ำไปแล้ว {auto.last_run_minutes} นาที แต่ความชื้นดินไม่เพิ่มขึ้น อาจไม่มีน้ำออก หรือเซนเซอร์เพี้ยน", now,
    )


def _why_not_by_sensors(sensors: list[SoilMoistureForecast], now: datetime) -> str | None:
    """People can weigh one good sensor against a bad one. The system waits until all of them can be believed."""
    for sensor in sensors:
        if sensor.advice in (Advice.CHECK_READING.value, Advice.CHECK_SENSOR.value) or sensor.current is None:
            return f"{sensor.display_name} ไม่มีค่าใหม่หรือค่าผิดปกติ"
        if now - ensure_utc(sensor.measured_at) > FRESH_WITHIN:
            return f"ค่าล่าสุดของ {sensor.display_name} เก่าเกินไป"
        if sensor.hours_measured < NEEDED_HOURS:
            return f"{sensor.display_name} มีข้อมูลไม่ถึง 3 วัน จึงยังไม่รู้ว่าค่าเชื่อได้หรือไม่"
    return None


async def _why_not_by_pump(db: AsyncSession, channel: RelayChannel, tz, now: datetime) -> str | None:
    pump = channel.display_name
    if channel.last_ack_at is None or now - ensure_utc(channel.last_ack_at) > HEARD_WITHIN:
        return f"อุปกรณ์ไม่ได้แจ้งสถานะของ {pump} มาเกิน 5 นาที"
    if channel.reported_state != "OFF":
        return f"{pump} เปิดอยู่แล้ว"
    if await db.scalar(select(AlertEvent.id).where(AlertEvent.relay_channel_id == channel.id, UNRESOLVED).limit(1)):
        return f"ยังมีเรื่อง {pump} ไม่ยืนยันว่าปิดค้างอยู่"
    if await db.scalar(
        select(RelaySchedule.id).where(RelaySchedule.channel_id == channel.id, RelaySchedule.enabled.is_(True)).limit(1)
    ):
        return f"{pump} มีเวลาเปิดปิดที่ตั้งไว้อยู่แล้ว"
    opened = await db.scalar(
        select(RelayCommand.created_at).where(
            RelayCommand.channel_id == channel.id, RelayCommand.target_state == "ON", RelayCommand.created_at > now - SOAK_TIME,
            or_(RelayCommand.acknowledged_at.is_not(None), RelayCommand.state == RelayCommandState.TIMEOUT),
        ).order_by(RelayCommand.created_at.desc()).limit(1)
    )
    return f"เพิ่งเปิด {pump} เมื่อ {thai_moment(ensure_utc(opened), tz)} ต้องรอให้น้ำซึมก่อน" if opened else None


async def start_run(
    db: AsyncSession, farm: Farm, plot: Plot, auto: AutoWatering,
    dry: SoilMoistureForecast, sensors: list[SoilMoistureForecast], now: datetime,
) -> tuple[IssuedRelayCommand, AlertEvent] | str | None:
    """Order one run for a plot that is due, or say why not. None when a run is not over yet or people water the plot.

    The caller commits before it sends the command. Nothing is tried twice: the pump gets one order a day.
    """
    # The settings page takes the locks in the same order.
    channel = await db.scalar(select(RelayChannel).where(RelayChannel.id == auto.channel_id).with_for_update())
    auto = await db.scalar(
        select(AutoWatering).where(AutoWatering.id == auto.id).with_for_update().execution_options(populate_existing=True)
    )
    if channel is None or auto is None or not auto.enabled or auto.channel_id != channel.id or auto.last_run_state in IN_PROGRESS:
        return None
    if not await only_simulated(db, farm.id, channel.station_id):
        return "สถานีของปั๊มนี้ไม่ใช่สถานีจำลอง"
    if auto.last_run_at and now - ensure_utc(auto.last_run_at) < SOAK_TIME:
        return None  # the water of that run is still on its way
    tz = resolve_tz(farm.timezone)
    if auto.last_run_at and ensure_utc(auto.last_run_at).astimezone(tz).date() == now.astimezone(tz).date():
        return "วันนี้ระบบสั่งปั๊มไปแล้ว 1 รอบ"
    plan = dry.watering
    if plan is None or not plan.should_take_minutes:
        return "ยังกรอกหัวจ่ายน้ำ ความกว้างของพุ่มใบ หรือรอบให้น้ำไม่ครบ"
    if why_not := _why_not_by_sensors(sensors, now) or await _why_not_by_pump(db, channel, tz, now):
        return why_not

    minutes = max(1, round(min(plan.should_take_minutes, auto.max_minutes)))
    issued = await create_relay_command(
        db, channel, target_state="ON", duration_seconds=minutes * 60, issued_by_id=auto.updated_by_id,
        origin=f"automatic watering of plot {plot.id}", now=now,
    )
    if issued is None:
        return f"{channel.display_name} ยังรอผลของคำสั่งก่อนหน้า"
    auto.last_run_at = now
    auto.last_run_command_id = issued.command.id
    auto.last_run_state = AutoRunState.OPENING.value
    auto.last_run_minutes = minutes
    auto.last_run_from_pct, auto.last_run_to_pct = dry.current, None

    capped = f" คำนวณได้ {round(plan.should_take_minutes):,} นาที แต่ตั้งไว้ไม่เกิน {auto.max_minutes} นาที" if plan.should_take_minutes > auto.max_minutes + 0.5 else ""
    litres = plan.give_litres_a_day * plan.every_days * minutes / plan.should_take_minutes
    event = AlertEvent(
        tenant_id=farm.tenant_id,
        farm_id=farm.id,
        plot_id=plot.id,
        source_device_id=dry.sensor_id,
        watering_notice=RUN_NOTICE,
        severity=AlertSeverity.INFO,
        state=AlertState.OPEN,
        triggered_value=dry.current,
        title=f"ระบบกำลังให้น้ำแปลง {plot.name}"[:200],
        message=(
            f"ความชื้นดิน {dry.current:.1f}% ต่ำกว่าเกณฑ์ {dry.water_below_today:g}% "
            f"ระบบสั่งเปิด {channel.display_name} {minutes} นาที (ราว {round(litres):,} ลิตรต่อต้น) แล้วปั๊มจะปิดเอง{capped} "
            "จากนั้นระบบจะดูว่าดินเปียกขึ้นหรือไม่"
        ),
        created_at=now,
    )
    db.add(event)
    return issued, event


async def auto_plots(db: AsyncSession, farm_id: UUID) -> dict[UUID, AutoWatering]:
    """The settings of the plots that the system waters, by plot."""
    return {
        auto.plot_id: auto for auto in await db.scalars(
            select(AutoWatering).where(and_(AutoWatering.farm_id == farm_id, AutoWatering.enabled.is_(True)))
        )
    }
