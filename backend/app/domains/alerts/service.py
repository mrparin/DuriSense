from datetime import datetime, timedelta, timezone
import logging
from uuid import UUID

from sqlalchemy import and_, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domains.alerts.models import (
    AlertEvent,
    AlertMetricType,
    AlertOperator,
    AlertRule,
    AlertSeverity,
    AlertState,
    NotificationPreference,
)
from app.domains.alerts.schemas import (
    AcknowledgeAlertRequest,
    AlertMetricsSummary,
    AlertEventResponse,
    AlertRuleCreate,
    AlertRuleResponse,
    AlertRuleUpdate,
    NotificationPreferenceResponse,
    NotificationPreferenceUpdate,
    ResolveAlertRequest,
)
from app.domains.identity.models import RoleCode, User
from app.domains.registry.access import check_farm_access
from app.domains.registry.models import Device, DeviceKind, Farm, FarmMembership
from app.domains.telemetry.models import SensorReading

logger = logging.getLogger("durisense-alerts")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# ==================== Alert Rules ====================

async def get_farm_alert_rules(db: AsyncSession, farm_id: UUID, user: User) -> list[AlertRuleResponse] | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    rules = (await db.scalars(
        select(AlertRule)
        .where(AlertRule.farm_id == farm_id)
        .order_by(desc(AlertRule.created_at))
    )).all()

    return [AlertRuleResponse.model_validate(r) for r in rules]


async def create_farm_alert_rule(
    db: AsyncSession,
    farm_id: UUID,
    req: AlertRuleCreate,
    user: User,
) -> AlertRuleResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    rule = AlertRule(
        tenant_id=farm.tenant_id,
        farm_id=farm.id,
        plot_id=req.plot_id,
        station_id=req.station_id,
        name=req.name,
        metric_type=req.metric_type,
        operator=req.operator,
        threshold_min=req.threshold_min,
        threshold_max=req.threshold_max,
        duration_seconds=req.duration_seconds,
        hysteresis=req.hysteresis,
        severity=req.severity,
        is_active=req.is_active,
        notify_channels=req.notify_channels,
        created_by_id=user.id,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return AlertRuleResponse.model_validate(rule)


async def update_farm_alert_rule(
    db: AsyncSession,
    farm_id: UUID,
    rule_id: UUID,
    req: AlertRuleUpdate,
    user: User,
) -> AlertRuleResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    rule = await db.scalar(
        select(AlertRule).where(
            AlertRule.id == rule_id,
            AlertRule.farm_id == farm_id,
        )
    )
    if not rule:
        return None

    if req.name is not None:
        rule.name = req.name
    if req.threshold_min is not None:
        rule.threshold_min = req.threshold_min
    if req.threshold_max is not None:
        rule.threshold_max = req.threshold_max
    if req.duration_seconds is not None:
        rule.duration_seconds = req.duration_seconds
    if req.hysteresis is not None:
        rule.hysteresis = req.hysteresis
    if req.severity is not None:
        rule.severity = req.severity
    if req.is_active is not None:
        rule.is_active = req.is_active
    if req.notify_channels is not None:
        rule.notify_channels = req.notify_channels
    if req.plot_id is not None:
        rule.plot_id = req.plot_id
    if req.station_id is not None:
        rule.station_id = req.station_id

    rule.updated_at = now_utc()
    await db.commit()
    await db.refresh(rule)
    return AlertRuleResponse.model_validate(rule)


async def delete_farm_alert_rule(
    db: AsyncSession,
    farm_id: UUID,
    rule_id: UUID,
    user: User,
) -> bool:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return False

    rule = await db.scalar(
        select(AlertRule).where(
            AlertRule.id == rule_id,
            AlertRule.farm_id == farm_id,
        )
    )
    if not rule:
        return False

    await db.delete(rule)
    await db.commit()
    return True


# ==================== Alert Events ====================

async def get_farm_alert_events(
    db: AsyncSession,
    farm_id: UUID,
    user: User,
    state: AlertState | None = None,
    limit: int = 50,
) -> list[AlertEventResponse] | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    query = (
        select(AlertEvent)
        .where(AlertEvent.farm_id == farm_id)
        .order_by(desc(AlertEvent.created_at))
        .limit(limit)
    )
    if state:
        query = query.where(AlertEvent.state == state)

    events = (await db.scalars(query)).all()

    # Enrich rule names and acknowledged_by user names
    rule_ids = {e.rule_id for e in events if e.rule_id}
    ack_user_ids = {e.acknowledged_by_id for e in events if e.acknowledged_by_id}

    rules = {}
    if rule_ids:
        r_list = (await db.scalars(select(AlertRule).where(AlertRule.id.in_(rule_ids)))).all()
        rules = {r.id: r.name for r in r_list}

    ack_users = {}
    if ack_user_ids:
        u_list = (await db.scalars(select(User).where(User.id.in_(ack_user_ids)))).all()
        ack_users = {u.id: u.full_name or u.email for u in u_list}

    res: list[AlertEventResponse] = []
    for e in events:
        res.append(AlertEventResponse(
            id=e.id,
            tenant_id=e.tenant_id,
            farm_id=e.farm_id,
            rule_id=e.rule_id,
            rule_name=rules.get(e.rule_id),
            station_id=e.station_id,
            plot_id=e.plot_id,
            severity=e.severity,
            state=e.state,
            triggered_value=e.triggered_value,
            title=e.title,
            message=e.message,
            acknowledged_by_id=e.acknowledged_by_id,
            acknowledged_by_name=ack_users.get(e.acknowledged_by_id) if e.acknowledged_by_id else None,
            acknowledged_at=e.acknowledged_at,
            acknowledge_note=e.acknowledge_note,
            resolved_at=e.resolved_at,
            resolve_reason=e.resolve_reason,
            created_at=e.created_at,
            updated_at=e.updated_at,
        ))

    return res


async def acknowledge_alert_event(
    db: AsyncSession,
    farm_id: UUID,
    event_id: UUID,
    req: AcknowledgeAlertRequest,
    user: User,
) -> AlertEventResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    event = await db.scalar(
        select(AlertEvent).where(
            AlertEvent.id == event_id,
            AlertEvent.farm_id == farm_id,
        )
    )
    if not event:
        return None

    now = now_utc()
    event.state = AlertState.ACKNOWLEDGED
    event.acknowledged_by_id = user.id
    event.acknowledged_at = now
    event.acknowledge_note = req.note
    event.updated_at = now

    await db.commit()
    await db.refresh(event)

    rule = await db.scalar(select(AlertRule).where(AlertRule.id == event.rule_id))
    return AlertEventResponse(
        id=event.id,
        tenant_id=event.tenant_id,
        farm_id=event.farm_id,
        rule_id=event.rule_id,
        rule_name=rule.name if rule else None,
        station_id=event.station_id,
        plot_id=event.plot_id,
        severity=event.severity,
        state=event.state,
        triggered_value=event.triggered_value,
        title=event.title,
        message=event.message,
        acknowledged_by_id=event.acknowledged_by_id,
        acknowledged_by_name=user.full_name or user.email,
        acknowledged_at=event.acknowledged_at,
        acknowledge_note=event.acknowledge_note,
        resolved_at=event.resolved_at,
        resolve_reason=event.resolve_reason,
        created_at=event.created_at,
        updated_at=event.updated_at,
    )


async def resolve_alert_event(
    db: AsyncSession,
    farm_id: UUID,
    event_id: UUID,
    req: ResolveAlertRequest,
    user: User,
) -> AlertEventResponse | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    event = await db.scalar(
        select(AlertEvent).where(
            AlertEvent.id == event_id,
            AlertEvent.farm_id == farm_id,
        )
    )
    if not event:
        return None

    now = now_utc()
    event.state = AlertState.RESOLVED
    event.resolved_at = now
    event.resolve_reason = req.reason or "Resolved by user"
    event.updated_at = now

    await db.commit()
    await db.refresh(event)

    rule = await db.scalar(select(AlertRule).where(AlertRule.id == event.rule_id))
    return AlertEventResponse(
        id=event.id,
        tenant_id=event.tenant_id,
        farm_id=event.farm_id,
        rule_id=event.rule_id,
        rule_name=rule.name if rule else None,
        station_id=event.station_id,
        plot_id=event.plot_id,
        severity=event.severity,
        state=event.state,
        triggered_value=event.triggered_value,
        title=event.title,
        message=event.message,
        acknowledged_by_id=event.acknowledged_by_id,
        acknowledged_by_name=user.full_name or user.email if event.acknowledged_by_id else None,
        acknowledged_at=event.acknowledged_at,
        acknowledge_note=event.acknowledge_note,
        resolved_at=event.resolved_at,
        resolve_reason=event.resolve_reason,
        created_at=event.created_at,
        updated_at=event.updated_at,
    )


async def get_alert_metrics_summary(
    db: AsyncSession,
    farm_id: UUID,
    user: User,
) -> AlertMetricsSummary | None:
    farm = await check_farm_access(db, farm_id, user)
    if not farm:
        return None

    open_count = await db.scalar(
        select(func.count(AlertEvent.id)).where(
            AlertEvent.farm_id == farm_id,
            AlertEvent.state == AlertState.OPEN,
        )
    ) or 0

    ack_count = await db.scalar(
        select(func.count(AlertEvent.id)).where(
            AlertEvent.farm_id == farm_id,
            AlertEvent.state == AlertState.ACKNOWLEDGED,
        )
    ) or 0

    crit_count = await db.scalar(
        select(func.count(AlertEvent.id)).where(
            AlertEvent.farm_id == farm_id,
            AlertEvent.severity == AlertSeverity.CRITICAL,
            AlertEvent.state.in_([AlertState.OPEN, AlertState.ACKNOWLEDGED]),
        )
    ) or 0

    warn_count = await db.scalar(
        select(func.count(AlertEvent.id)).where(
            AlertEvent.farm_id == farm_id,
            AlertEvent.severity == AlertSeverity.WARNING,
            AlertEvent.state.in_([AlertState.OPEN, AlertState.ACKNOWLEDGED]),
        )
    ) or 0

    rules_count = await db.scalar(
        select(func.count(AlertRule.id)).where(
            AlertRule.farm_id == farm_id,
            AlertRule.is_active.is_(True),
        )
    ) or 0

    return AlertMetricsSummary(
        open_count=open_count,
        acknowledged_count=ack_count,
        critical_count=crit_count,
        warning_count=warn_count,
        active_rules_count=rules_count,
    )


# ==================== User Inbox & Preferences ====================

async def get_user_notification_inbox(
    db: AsyncSession,
    user: User,
    limit: int = 20,
) -> list[AlertEventResponse]:
    is_admin = any(role.code == RoleCode.ADMIN for role in user.roles)
    if is_admin:
        farm_ids = (await db.scalars(select(Farm.id))).all()
    else:
        farm_ids = (await db.scalars(
            select(FarmMembership.farm_id).where(
                FarmMembership.user_id == user.id,
                FarmMembership.active.is_(True),
            )
        )).all()

    if not farm_ids:
        return []

    events = (await db.scalars(
        select(AlertEvent)
        .where(
            AlertEvent.farm_id.in_(farm_ids),
            AlertEvent.state.in_([AlertState.OPEN, AlertState.ACKNOWLEDGED]),
        )
        .order_by(desc(AlertEvent.created_at))
        .limit(limit)
    )).all()

    rule_ids = {e.rule_id for e in events if e.rule_id}
    rules = {}
    if rule_ids:
        r_list = (await db.scalars(select(AlertRule).where(AlertRule.id.in_(rule_ids)))).all()
        rules = {r.id: r.name for r in r_list}

    res: list[AlertEventResponse] = []
    for e in events:
        res.append(AlertEventResponse(
            id=e.id,
            tenant_id=e.tenant_id,
            farm_id=e.farm_id,
            rule_id=e.rule_id,
            rule_name=rules.get(e.rule_id),
            station_id=e.station_id,
            plot_id=e.plot_id,
            severity=e.severity,
            state=e.state,
            triggered_value=e.triggered_value,
            title=e.title,
            message=e.message,
            acknowledged_by_id=e.acknowledged_by_id,
            acknowledged_by_name=None,
            acknowledged_at=e.acknowledged_at,
            acknowledge_note=e.acknowledge_note,
            resolved_at=e.resolved_at,
            resolve_reason=e.resolve_reason,
            created_at=e.created_at,
            updated_at=e.updated_at,
        ))
    return res


async def get_notification_preferences(
    db: AsyncSession,
    user: User,
) -> NotificationPreferenceResponse:
    pref = await db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
    if not pref:
        # Create default
        pref = NotificationPreference(
            user_id=user.id,
            tenant_id=user.tenant_id,
            email_enabled=True,
            in_app_enabled=True,
            quiet_hours_start=None,
            quiet_hours_end=None,
            min_severity=AlertSeverity.INFO,
        )
        db.add(pref)
        await db.commit()
        await db.refresh(pref)

    return NotificationPreferenceResponse.model_validate(pref)


async def update_notification_preferences(
    db: AsyncSession,
    user: User,
    req: NotificationPreferenceUpdate,
) -> NotificationPreferenceResponse:
    pref = await db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
    if not pref:
        pref = NotificationPreference(
            user_id=user.id,
            tenant_id=user.tenant_id,
            email_enabled=True if req.email_enabled is None else req.email_enabled,
            in_app_enabled=True if req.in_app_enabled is None else req.in_app_enabled,
            quiet_hours_start=req.quiet_hours_start,
            quiet_hours_end=req.quiet_hours_end,
            min_severity=req.min_severity or AlertSeverity.INFO,
        )
        db.add(pref)
    else:
        if req.email_enabled is not None:
            pref.email_enabled = req.email_enabled
        if req.in_app_enabled is not None:
            pref.in_app_enabled = req.in_app_enabled
        if req.quiet_hours_start is not None:
            pref.quiet_hours_start = req.quiet_hours_start
        if req.quiet_hours_end is not None:
            pref.quiet_hours_end = req.quiet_hours_end
        if req.min_severity is not None:
            pref.min_severity = req.min_severity
        pref.updated_at = now_utc()

    await db.commit()
    await db.refresh(pref)
    return NotificationPreferenceResponse.model_validate(pref)


# ==================== Evaluation Engine ====================

# Ingested metric_key -> AlertRule.metric_type
METRIC_KEY_TO_RULE_TYPE = {
    "soil_moisture": AlertMetricType.SOIL_MOISTURE.value,
    "soil_ec": AlertMetricType.SOIL_EC.value,
    "soil_ph": AlertMetricType.SOIL_PH.value,
    "soil_temperature": AlertMetricType.SOIL_TEMP.value,
    "air_temperature": AlertMetricType.AIR_TEMP.value,
    "air_relative_humidity": AlertMetricType.AIR_HUMIDITY.value,
}

# A faulty sensor must neither raise nor resolve an agronomic alert.
UNTRUSTED_QUALITIES = ("out_of_bounds", "error", "missing", "suspect")


def is_breach(rule: AlertRule, value: float) -> bool:
    low = rule.threshold_min is not None and value < rule.threshold_min
    high = rule.threshold_max is not None and value > rule.threshold_max
    if rule.operator == AlertOperator.LESS_THAN:
        return low
    if rule.operator == AlertOperator.GREATER_THAN:
        return high
    return rule.operator == AlertOperator.OUT_OF_RANGE and (low or high)


METRIC_TEXT = {
    AlertMetricType.SOIL_MOISTURE.value: ("ความชื้นดิน", " %"),
    AlertMetricType.SOIL_EC.value: ("ความเค็มของดิน (EC)", " µS/cm"),
    AlertMetricType.SOIL_PH.value: ("ความเป็นกรด-ด่างของดิน (pH)", ""),
    AlertMetricType.SOIL_TEMP.value: ("อุณหภูมิดิน", " °C"),
    AlertMetricType.AIR_TEMP.value: ("อุณหภูมิอากาศ", " °C"),
    AlertMetricType.AIR_HUMIDITY.value: ("ความชื้นอากาศ", " %RH"),
}


def breach_message(rule: AlertRule, source_name: str, value: float) -> str:
    label, unit = METRIC_TEXT.get(rule.metric_type, (rule.metric_type, ""))
    too_low = rule.operator != AlertOperator.GREATER_THAN and rule.threshold_min is not None and value < rule.threshold_min
    side, limit = ("ต่ำกว่า", rule.threshold_min) if too_low else ("สูงกว่า", rule.threshold_max)
    return f"{source_name} วัด{label} ได้ {value:.1f}{unit} {side}ที่กำหนดไว้ {limit:g}{unit}"


def is_recovered(rule: AlertRule, value: float) -> bool:
    """True once the value is back in range by at least the hysteresis margin."""
    margin = rule.hysteresis or 0.0
    above_min = rule.threshold_min is None or value >= rule.threshold_min + margin
    below_max = rule.threshold_max is None or value <= rule.threshold_max - margin
    if rule.operator == AlertOperator.LESS_THAN:
        return above_min
    if rule.operator == AlertOperator.GREATER_THAN:
        return below_max
    if (
        rule.threshold_min is not None
        and rule.threshold_max is not None
        and rule.threshold_max - rule.threshold_min < 2 * margin
    ):
        return not is_breach(rule, value)  # The margins overlap, so no value could satisfy both.
    return above_min and below_max


def _trusted_readings(source: Device, metric_key: str):
    source_filter = (
        SensorReading.sensor_id == source.id
        if source.kind == DeviceKind.SOIL_SENSOR
        else and_(SensorReading.station_id == source.id, SensorReading.sensor_id.is_(None))
    )
    return select(SensorReading).where(
        SensorReading.tenant_id == source.tenant_id,
        SensorReading.farm_id == source.farm_id,
        source_filter,
        SensorReading.metric_key == metric_key,
        SensorReading.normalized_value.is_not(None),
        SensorReading.quality.not_in(UNTRUSTED_QUALITIES),
    )


async def _breach_lasted(
    db: AsyncSession, rule: AlertRule, source: Device, metric_key: str, observed_at: datetime
) -> bool:
    """Whether the value stayed in breach for rule.duration_seconds, so a single spike does not alert."""
    if rule.duration_seconds <= 0:
        return True
    window_start = observed_at - timedelta(seconds=rule.duration_seconds)
    readings = _trusted_readings(source, metric_key)
    before_window = await db.scalar(
        readings.where(SensorReading.observed_at <= window_start)
        .order_by(desc(SensorReading.observed_at)).limit(1)
    )
    if before_window is None or not is_breach(rule, before_window.normalized_value):
        return False
    in_window = (await db.scalars(readings.with_only_columns(SensorReading.normalized_value).where(
        SensorReading.observed_at > window_start,
        SensorReading.observed_at <= observed_at,
    ))).all()
    return all(is_breach(rule, value) for value in in_window)


async def evaluate_readings(
    db: AsyncSession,
    *,
    station: Device,
    source: Device,
    plot_id: UUID | None,
    readings: dict[str, float],
    observed_at: datetime,
) -> list[AlertEvent]:
    """Evaluate one stored telemetry message against the farm's active rules.

    `source` is the device that measured the values: the station itself or a soil sensor. Events are
    tracked per rule and source, so a wet plot cannot resolve the alert of a dry one.
    Callers must not run this concurrently, or the same breach could open two events.
    """
    metric_keys = {METRIC_KEY_TO_RULE_TYPE[key]: key for key in readings if key in METRIC_KEY_TO_RULE_TYPE}
    if not metric_keys:
        return []
    rules = (await db.scalars(
        select(AlertRule).where(
            AlertRule.farm_id == source.farm_id,
            AlertRule.is_active.is_(True),
            AlertRule.metric_type.in_(list(metric_keys)),
            AlertRule.operator != AlertOperator.OFFLINE_TIMEOUT.value,
        )
    )).all()

    changed: list[AlertEvent] = []
    now = now_utc()
    for rule in rules:
        if rule.plot_id and rule.plot_id != plot_id:
            continue
        if rule.station_id and rule.station_id != station.id:
            continue
        metric_key = metric_keys[rule.metric_type]
        value = readings[metric_key]
        newer = await db.scalar(
            _trusted_readings(source, metric_key).with_only_columns(SensorReading.id)
            .where(SensorReading.observed_at > observed_at).limit(1)
        )
        if newer:
            continue  # Delayed message: it no longer describes the current condition.

        open_event = await db.scalar(
            select(AlertEvent).where(
                AlertEvent.rule_id == rule.id,
                AlertEvent.source_device_id == source.id,
                AlertEvent.state.in_([AlertState.OPEN, AlertState.ACKNOWLEDGED]),
            ).limit(1)
        )
        if open_event is None:
            if is_breach(rule, value) and await _breach_lasted(db, rule, source, metric_key, observed_at):
                event = AlertEvent(
                    tenant_id=rule.tenant_id,
                    farm_id=rule.farm_id,
                    rule_id=rule.id,
                    station_id=station.id,
                    source_device_id=source.id,
                    plot_id=plot_id,
                    severity=rule.severity,
                    state=AlertState.OPEN,
                    triggered_value=value,
                    title=rule.name,
                    message=breach_message(rule, source.display_name, value),
                    created_at=now,
                )
                db.add(event)
                changed.append(event)
        elif not is_breach(rule, value) and is_recovered(rule, value):
            open_event.state = AlertState.RESOLVED
            open_event.resolved_at = now
            open_event.resolve_reason = f"ค่ากลับมาปกติแล้ว ({value:.1f}{METRIC_TEXT[rule.metric_type][1]})"
            open_event.updated_at = now
            changed.append(open_event)

    if changed:
        await db.commit()
    return changed
