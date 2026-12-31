"""Alerts for stations whose battery is low. Every station that reports its battery is watched, without a rule.

The MQTT ingestor runs this, so it must not depend on the web layer.
"""

from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.alerts.models import AlertEvent, AlertSeverity, AlertState
from app.domains.registry.models import Device, DeviceStatus, Farm, FarmStatus
from app.domains.telemetry.models import DeviceHealthHistory
from app.domains.telemetry.service import LOW_BATTERY_STATUSES, get_battery_status

LOW_BATTERY = "LOW_BATTERY"
# Above the 20% where it counts as low, so that a battery at the limit does not alert again and again.
GOOD_FROM_PCT = 25.0


def _is_good(report: DeviceHealthHistory) -> bool:
    return report.battery_ok is True if report.battery_pct is None else report.battery_pct >= GOOD_FROM_PCT


async def report_battery(
    db: AsyncSession, station: Device, report: DeviceHealthHistory, now: datetime
) -> AlertEvent | None:
    """Open or resolve the alert of one station after its report was stored. The caller commits.

    An alert that a person has closed does not come back before the battery has been good again.
    Callers must not run this concurrently, or one low battery could open two alerts.
    """
    battery = get_battery_status(report.battery_pct, report.battery_ok)
    if battery == "UNKNOWN":
        return None
    reports = select(DeviceHealthHistory.id).where(
        DeviceHealthHistory.tenant_id == station.tenant_id, DeviceHealthHistory.station_id == station.id,
    ).limit(1)
    if await db.scalar(reports.where(DeviceHealthHistory.recorded_at > report.recorded_at)):
        return None  # A delayed message: it no longer describes the battery.

    alert = await db.scalar(
        select(AlertEvent).where(AlertEvent.source_device_id == station.id, AlertEvent.device_notice == LOW_BATTERY)
        .order_by(AlertEvent.created_at.desc()).limit(1)
    )
    level = "" if report.battery_pct is None else f"เหลือ {report.battery_pct:.0f}%"
    if alert is not None and alert.state != AlertState.RESOLVED:
        if not _is_good(report):
            return None
        alert.state = AlertState.RESOLVED
        alert.resolved_at = alert.updated_at = now
        alert.resolve_reason = f"แบตเตอรี่กลับมาปกติแล้ว {level}".strip()
        return alert

    if battery not in LOW_BATTERY_STATUSES or station.status != DeviceStatus.ACTIVE:
        return None
    if await db.scalar(select(Farm.status).where(Farm.id == station.farm_id)) != FarmStatus.ACTIVE:
        return None
    if alert is not None and not await db.scalar(reports.where(
        DeviceHealthHistory.created_at > alert.created_at,  # when it was stored: the clock of a station can be wrong
        or_(
            DeviceHealthHistory.battery_pct >= GOOD_FROM_PCT,
            and_(DeviceHealthHistory.battery_pct.is_(None), DeviceHealthHistory.battery_ok.is_(True)),
        ),
    )):
        return None
    event = AlertEvent(
        tenant_id=station.tenant_id,
        farm_id=station.farm_id,
        plot_id=station.plot_id,
        station_id=station.id,
        source_device_id=station.id,
        device_notice=LOW_BATTERY,
        severity=AlertSeverity.WARNING,
        state=AlertState.OPEN,
        triggered_value=report.battery_pct,
        title=f"แบตเตอรี่ของ {station.display_name} อ่อน"[:200],
        message=(
            f"{station.display_name} แจ้งว่าแบตเตอรี่อ่อน {level}".strip()
            + " ถ้าแบตเตอรี่หมด สถานีจะหยุดส่งข้อมูล ควรชาร์จหรือเปลี่ยนแบตเตอรี่"
        ),
        created_at=now,
    )
    db.add(event)
    return event
