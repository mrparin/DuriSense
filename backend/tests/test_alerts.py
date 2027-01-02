import pytest
from pydantic import ValidationError
from sqlalchemy import delete, func, select

from app.db.session import SessionLocal
from app.domains.alerts.models import (
    AlertMetricType,
    AlertOperator,
    AlertRule,
    AlertSeverity,
    AlertState,
    NotificationPreference,
)
from app.domains.alerts.schemas import (
    AcknowledgeAlertRequest,
    AlertRuleCreate,
    AlertRuleUpdate,
    NotificationPreferenceUpdate,
    ResolveAlertRequest,
)
from app.domains.alerts.service import is_breach, is_recovered
from app.domains.identity.models import Membership
from .test_auth import login, register_and_activate
from .test_registry import mutation_headers


async def test_alert_enums_and_schemas():
    assert AlertSeverity.WARNING == "WARNING"
    assert AlertState.OPEN == "OPEN"
    assert AlertMetricType.SOIL_MOISTURE == "SOIL_MOISTURE"
    assert AlertOperator.LESS_THAN == "LESS_THAN"

    rule_req = AlertRuleCreate(
        name="ดินแห้งเกินไป แปลงโซน 1",
        metric_type="SOIL_MOISTURE",
        operator="LESS_THAN",
        threshold_min=30.0,
        severity=AlertSeverity.WARNING,
        duration_seconds=300,
        hysteresis=2.0,
        notify_channels=["IN_APP", "EMAIL"],
    )
    assert rule_req.name == "ดินแห้งเกินไป แปลงโซน 1"
    assert rule_req.threshold_min == 30.0
    assert rule_req.hysteresis == 2.0

    ack_req = AcknowledgeAlertRequest(note="กำลังตรวจสอบวาล์วน้ำ")
    assert ack_req.note == "กำลังตรวจสอบวาล์วน้ำ"

    resolve_req = ResolveAlertRequest(reason="เปิดน้ำรดแปลงแล้ว ค่ากลับสู่ปกติ")
    assert resolve_req.reason == "เปิดน้ำรดแปลงแล้ว ค่ากลับสู่ปกติ"

    pref_req = NotificationPreferenceUpdate(
        email_enabled=True,
        in_app_enabled=True,
        quiet_hours_start="23:00",
        quiet_hours_end="06:00",
    )
    assert pref_req.quiet_hours_start == "23:00"


def make_rule(operator, low=None, high=None, hysteresis=0.0):
    return AlertRule(operator=operator, threshold_min=low, threshold_max=high, hysteresis=hysteresis)


def test_breach_and_hysteresis_recovery():
    dry = make_rule("LESS_THAN", low=30.0, hysteresis=2.0)
    assert is_breach(dry, 28.5)
    assert not is_breach(dry, 30.5) and not is_recovered(dry, 30.5)  # inside the hysteresis band
    assert is_recovered(dry, 32.0)

    hot = make_rule("GREATER_THAN", high=40.0, hysteresis=1.5)
    assert is_breach(hot, 42.0)
    assert not is_recovered(hot, 39.5)
    assert is_recovered(hot, 38.5)

    ph = make_rule("OUT_OF_RANGE", low=5.5, high=7.0, hysteresis=0.2)
    assert is_breach(ph, 5.0) and is_breach(ph, 7.5)
    assert not is_recovered(ph, 6.9)
    assert is_recovered(ph, 6.0)

    narrow = make_rule("OUT_OF_RANGE", low=6.0, high=6.2, hysteresis=1.0)
    assert is_recovered(narrow, 6.1)


@pytest.mark.parametrize("operator, threshold", [
    ("LESS_THAN", {"threshold_max": 40.0}),
    ("GREATER_THAN", {"threshold_min": 35.0}),
    ("OUT_OF_RANGE", {}),
])
def test_rule_that_could_never_fire_is_rejected(operator, threshold):
    with pytest.raises(ValidationError):
        AlertRuleCreate(name="rule", metric_type="AIR_TEMP", operator=operator, **threshold)


def test_offline_rule_needs_no_threshold():
    AlertRuleCreate(name="offline", metric_type="OFFLINE_TIMEOUT", operator="OFFLINE_TIMEOUT", duration_seconds=300)


PREFERENCES = "/api/v1/notifications/preferences"


@pytest.mark.parametrize("in_organisation", [True, False])
async def test_notification_settings_are_saved(client, in_organisation):
    await register_and_activate(client)
    headers = mutation_headers((await login(client)).json()["csrf_token"])
    if not in_organisation:  # like an administrator
        async with SessionLocal() as db:
            await db.execute(delete(Membership))
            await db.commit()

    shown = await client.get(PREFERENCES)
    assert shown.status_code == 200, shown.text
    settings = {key: value for key, value in shown.json().items() if key not in ("id", "user_id")}
    assert settings == {
        "email_enabled": True, "in_app_enabled": True, "quiet_hours_start": None, "quiet_hours_end": None,
        "min_severity": "INFO", "email_info": False,
    }
    async with SessionLocal() as db:  # looking at the settings does not store any
        assert await db.scalar(select(func.count(NotificationPreference.id))) == 0

    for change in (
        {"email_enabled": False, "quiet_hours_start": "22:00", "quiet_hours_end": "05:30", "min_severity": "CRITICAL"},
        {"in_app_enabled": False, "email_info": True},
        {"quiet_hours_start": None, "quiet_hours_end": None, "min_severity": "WARNING"},
    ):
        settings |= change
        saved = await client.put(PREFERENCES, json=change, headers=headers)
        assert saved.status_code == 200, saved.text
        assert saved.json() == (await client.get(PREFERENCES)).json()
        assert {key: saved.json()[key] for key in settings} == settings

    refused = await client.put(PREFERENCES, json={"quiet_hours_start": "25:00"}, headers=headers)
    assert refused.status_code == 422
