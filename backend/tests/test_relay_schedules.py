"""Schedules run through the ingestor's real entry point, with the clock set by the test."""

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.core.timezones import resolve_tz
from app.db.session import SessionLocal
from app.domains.alerts.models import AlertEvent
from app.domains.identity.models import AuditLog
from app.domains.operations.models import RelayCommand, RelaySchedule
from app.domains.operations.relay_schedules import MISSED_REASON, due_run, next_start, overlaps, run_minutes

from .test_auth import login
from .test_ingestor import ingestor  # noqa: F401
from .test_operations import device_ack, relay, send, set_up_station
from .test_registry import mutation_headers, register_tenant_colleague

BANGKOK = ZoneInfo("Asia/Bangkok")
EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]


def bangkok(day, hour, minute=0, second=0):
    """2027-01-04 is a Monday."""
    return datetime(2027, 1, day, hour, minute, second, tzinfo=BANGKOK)


def plan(start="06:00", end="06:30", days=EVERY_DAY, since=None, **extra):
    return RelaySchedule(
        start_time=start, end_time=end, days=days, enabled=True,
        effective_from=since or bangkok(1, 0), **extra,
    )


def test_run_length_and_overlap():
    assert (run_minutes("06:00", "06:30"), run_minutes("22:00", "02:00")) == (30, 240)
    assert overlaps(plan(), plan("06:29", "07:00"))
    assert overlaps(plan("05:00", "08:00"), plan())
    assert not overlaps(plan(), plan("06:30", "07:00"))
    assert not overlaps(plan(days=[0]), plan(days=[1]))
    # Sunday night runs into Monday morning, also across the end of the week.
    assert overlaps(plan("22:00", "02:00", days=[6]), plan("01:00", "01:30", days=[0]))
    assert not overlaps(plan("22:00", "02:00", days=[6]), plan("01:00", "01:30", days=[6]))


def test_planned_runs_follow_the_farm_clock():
    monday = plan(days=[0])
    assert next_start(monday, BANGKOK, bangkok(4, 5, 59)) == bangkok(4, 6)
    assert next_start(monday, BANGKOK, bangkok(4, 6)) == bangkok(11, 6)
    assert due_run(monday, BANGKOK, bangkok(4, 5, 59, 59)) is None
    assert due_run(monday, BANGKOK, bangkok(4, 6)) == (bangkok(4, 6), bangkok(4, 6, 30))
    assert due_run(plan(days=[0], last_run_at=bangkok(4, 6)), BANGKOK, bangkok(4, 6, 1)) is None
    # Saved after the start: that day is left alone.
    assert due_run(plan(days=[0], since=bangkok(4, 6, 0, 1)), BANGKOK, bangkok(4, 6, 2)) is None
    # After midnight the run still belongs to the evening before.
    night = plan("22:00", "02:00", days=[0])
    assert due_run(night, BANGKOK, bangkok(5, 0, 1)) == (bangkok(4, 22), bangkok(5, 2))

    disabled = plan()
    disabled.enabled = False
    assert next_start(disabled, BANGKOK, bangkok(4, 5)) is None
    assert due_run(disabled, BANGKOK, bangkok(4, 6)) is None


@pytest.mark.parametrize("name", ["No/Such_Zone", "../etc/passwd", "Asia", "a\0b"])
def test_an_unusable_timezone_does_not_stop_the_runner(name):
    assert resolve_tz(name) is timezone.utc


@pytest.fixture
def run_at(ingestor, monkeypatch):  # noqa: F811
    async def run(moment):
        monkeypatch.setattr(ingestor, "now_utc", lambda: moment.astimezone(timezone.utc))
        await ingestor.run_schedules_once()
    return run


async def add(client, farm_id, channel, headers, **body):
    return await client.post(
        f"/api/v1/farms/{farm_id}/relays/{channel['id']}/schedules",
        json={"start_time": "06:00", "end_time": "06:30", "days": EVERY_DAY, **body}, headers=headers,
    )


async def backdate(schedule_id, since):
    """Pretend the schedule was saved earlier, so that test times count as planned."""
    async with SessionLocal() as db:
        (await db.get(RelaySchedule, UUID(schedule_id))).effective_from = since.astimezone(timezone.utc)
        await db.commit()


async def commands():
    async with SessionLocal() as db:
        return (await db.scalars(select(RelayCommand).order_by(RelayCommand.created_at))).all()


async def test_a_schedule_opens_once_and_lets_the_device_close(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    created = await add(client, farm_id, ch1, headers)
    assert created.status_code == 201, created.text
    schedule = created.json()
    assert (schedule["last_run_at"], schedule["last_run_ok"]) == (None, None)
    assert datetime.fromisoformat(schedule["next_run_at"]) > datetime.now(timezone.utc)
    await backdate(schedule["id"], bangkok(4, 0))

    await run_at(bangkok(4, 5, 59, 59))
    assert sent_relay_messages == []
    await run_at(bangkok(4, 6, 0, 10))
    await run_at(bangkok(4, 6, 0, 20))
    await run_at(bangkok(4, 6, 40))
    assert len(sent_relay_messages) == 1
    payload = sent_relay_messages[0][1]
    # It started 10 seconds late, so it runs 10 seconds shorter and still ends at 06:30.
    assert (payload["relay_channel"], payload["desired_state"], payload["duration_seconds"]) == (1, "ON", 1790)

    (command,) = await commands()
    assert command.schedule_id == UUID(schedule["id"])
    shown = (await relay(client, farm_id, ch1))["schedules"][0]
    assert datetime.fromisoformat(shown["last_run_at"]) == bangkok(4, 6)

    await device_ack(ch1, str(command.id))
    assert (await relay(client, farm_id, ch1))["schedules"][0]["last_run_ok"] is True
    await run_at(bangkok(5, 6))
    assert len(sent_relay_messages) == 2


async def test_switching_off_by_hand_is_not_undone(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    schedule = (await add(client, farm_id, ch1, headers)).json()
    await backdate(schedule["id"], bangkok(4, 0))
    await run_at(bangkok(4, 6))
    await device_ack(ch1, str((await commands())[0].id))

    assert (await send(client, farm_id, ch1, headers, state="OFF")).status_code == 202
    await run_at(bangkok(4, 6, 1))
    await run_at(bangkok(4, 6, 4))
    assert [payload["desired_state"] for _, payload in sent_relay_messages] == ["ON", "OFF"]


async def test_a_late_start_keeps_the_end_and_a_missed_one_is_reported(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, ch2, ch3, _) = await set_up_station(client)
    late = (await add(client, farm_id, ch1, headers)).json()
    short = (await add(client, farm_id, ch2, headers, end_time="06:03")).json()
    for schedule in (late, short):
        await backdate(schedule["id"], bangkok(4, 0))

    await run_at(bangkok(4, 6, 3))  # Down until 06:03: 27 minutes are left, but the short run is over.
    assert [payload["duration_seconds"] for _, payload in sent_relay_messages] == [27 * 60]
    missed = (await relay(client, farm_id, ch2))["schedules"][0]
    assert (missed["last_run_ok"], missed["last_run_error"]) == (False, MISSED_REASON)

    await run_at(bangkok(5, 6, 6))  # Down for more than the grace period: nothing starts.
    assert len(sent_relay_messages) == 1
    missed = (await relay(client, farm_id, ch1))["schedules"][0]
    assert (missed["last_run_ok"], missed["last_run_error"]) == (False, MISSED_REASON)
    assert datetime.fromisoformat(missed["last_run_at"]) == bangkok(5, 6)


async def test_failures_are_shown_and_do_not_block_other_channels(client, run_at, ingestor, monkeypatch, sent_relay_messages):  # noqa: F811
    farm_id, headers, (ch1, ch2, ch3, _) = await set_up_station(client)
    for channel in (ch1, ch2, ch3):
        await backdate((await add(client, farm_id, channel, headers)).json()["id"], bangkok(4, 0))
    healthy = ingestor.start_due_schedule

    async def refuse_first(topic, payload):
        if payload["relay_channel"] == 1:
            raise ConnectionRefusedError
        sent_relay_messages.append((topic, payload))

    async def crash_second(db, schedule_id, channel_id, now):
        if channel_id == UUID(ch2["id"]):
            raise RuntimeError("broken row")
        return await healthy(db, schedule_id, channel_id, now)

    monkeypatch.setattr("app.domains.operations.relay_dispatch.publish_relay_message", refuse_first)
    monkeypatch.setattr(ingestor, "start_due_schedule", crash_second)
    await run_at(bangkok(4, 6))
    await run_at(bangkok(4, 6, 1))
    assert [payload["relay_channel"] for _, payload in sent_relay_messages] == [3]
    failed = (await relay(client, farm_id, ch1))["schedules"][0]
    assert (failed["last_run_ok"], failed["last_run_error"]) == (False, "ส่งคำสั่งไปไม่ถึงอุปกรณ์")


async def test_a_schedule_waits_for_a_pending_command(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    await backdate((await add(client, farm_id, ch1, headers)).json()["id"], bangkok(4, 0))
    manual = (await send(client, farm_id, ch1, headers, duration=60)).json()
    async with SessionLocal() as db:
        (await db.get(RelayCommand, UUID(manual["id"]))).created_at = bangkok(4, 5, 59, 55).astimezone(timezone.utc)
        await db.commit()

    await run_at(bangkok(4, 6))
    assert len(sent_relay_messages) == 1
    await device_ack(ch1, manual["id"])
    await run_at(bangkok(4, 6, 0, 10))
    assert [payload["duration_seconds"] for _, payload in sent_relay_messages] == [60, 1790]


async def test_schedules_can_be_edited_disabled_and_deleted(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, ch2, *_) = await set_up_station(client)
    base = f"/api/v1/farms/{farm_id}/relays/{ch1['id']}/schedules"
    first = (await add(client, farm_id, ch1, headers, days=[4, 0, 0])).json()
    assert first["days"] == [0, 4]

    clash = await add(client, farm_id, ch1, headers, start_time="06:15", end_time="07:00", days=[4])
    assert (clash.status_code, clash.json()["code"]) == (409, "RELAY_SCHEDULE_OVERLAP")
    assert (await add(client, farm_id, ch2, headers)).status_code == 201
    second = await add(client, farm_id, ch1, headers, start_time="06:15", end_time="07:00", days=[4], enabled=False)
    assert (second.status_code, second.json()["next_run_at"]) == (201, None)

    body = {"start_time": "06:15", "end_time": "07:00", "days": [4], "enabled": True}
    url = f"{base}/{second.json()['id']}"
    assert (await client.put(url, json=body, headers=headers)).status_code == 409
    assert (await relay(client, farm_id, ch1))["schedules"][1]["enabled"] is False
    # A schedule never clashes with itself.
    moved = await client.put(f"{base}/{first['id']}", json={**body, "start_time": "06:20"}, headers=headers)
    assert (moved.status_code, moved.json()["start_time"]) == (200, "06:20")
    # The other channel's schedule cannot be reached through this channel.
    other = (await relay(client, farm_id, ch2))["schedules"][0]["id"]
    assert (await client.delete(f"{base}/{other}", headers=headers)).status_code == 404

    await backdate(first["id"], bangkok(4, 0))
    assert (await client.delete(f"{base}/{first['id']}", headers=headers)).status_code == 204
    await run_at(bangkok(8, 6, 21))
    assert [payload["relay_channel"] for _, payload in sent_relay_messages] == []
    assert [item["id"] for item in (await relay(client, farm_id, ch1))["schedules"]] == [second.json()["id"]]

    async with SessionLocal() as db:
        actions = set(await db.scalars(select(AuditLog.action)))
    assert {f"operations.relay_schedule_{verb}" for verb in ("created", "updated", "deleted")} <= actions


@pytest.mark.parametrize("bad", [
    {"start_time": "6:00"}, {"start_time": "24:00"}, {"end_time": "06:60"}, {"end_time": "06:00"},
    {"days": []}, {"days": [7]}, {"days": [-1]}, {"start_time": None},
])
async def test_unusable_times_are_rejected(client, bad):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    assert (await add(client, farm_id, ch1, headers, **bad)).status_code == 422


async def test_a_decommissioned_station_is_never_switched_on(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    await backdate((await add(client, farm_id, ch1, headers)).json()["id"], bangkok(4, 0))
    stopped = await client.request(
        "DELETE", f"/api/v1/devices/{ch1['station_id']}", json={"reason": "ถอดออกแล้ว"}, headers=headers
    )
    assert stopped.status_code == 200, stopped.text
    await run_at(bangkok(4, 6))
    assert sent_relay_messages == []
    assert (await relay(client, farm_id, ch1))["schedules"][0]["next_run_at"] is None


@pytest.fixture
def no_ack_at(ingestor, run_at):  # noqa: F811
    """Let the pending commands time out, then run the schedules."""
    async def run(moment):
        await run_at(moment)
        await ingestor.run_maintenance_once(moment)
        await run_at(moment)
    return run


async def bell(client):
    response = await client.get("/api/v1/notifications/inbox")
    assert response.status_code == 200, response.text
    return response.json()


async def alerts(client, farm_id):
    response = await client.get(f"/api/v1/farms/{farm_id}/alerts/events")
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_run_without_an_answer_rings_the_bell_once(client, run_at, no_ack_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    renamed = await client.patch(
        f"/api/v1/farms/{farm_id}/relays/{ch1['id']}", json={"display_name": "ปั๊มน้ำแปลงบน"}, headers=headers
    )
    assert renamed.status_code == 200, renamed.text
    await backdate((await add(client, farm_id, ch1, headers)).json()["id"], bangkok(4, 0))

    await run_at(bangkok(4, 6))
    await run_at(bangkok(4, 6, 0, 10))
    assert await bell(client) == []  # The device may still answer.

    await no_ack_at(bangkok(4, 6, 0, 30))
    await no_ack_at(bangkok(4, 6, 10))
    (alert,) = await bell(client)
    assert (alert["severity"], alert["state"], alert["rule_id"], alert["rule_name"]) == ("CRITICAL", "OPEN", None, None)
    assert (alert["station_id"], alert["plot_id"]) == (ch1["station_id"], ch1["plot_id"])
    assert alert["title"] == "ปั๊มน้ำแปลงบน เปิดตามเวลาไม่สำเร็จ"
    assert "สถานี ZoneA" in alert["message"] and "06:00 น. วันที่ 4 ม.ค." in alert["message"]
    assert "อุปกรณ์ไม่ตอบกลับในเวลาที่กำหนด" in alert["message"]
    shown = (await relay(client, farm_id, ch1))["schedules"][0]
    assert (shown["last_run_ok"], shown["last_run_error"]) == (False, "อุปกรณ์ไม่ตอบกลับในเวลาที่กำหนด")

    # Closing it by hand is final for this run; the next day's failure is news again.
    closed = await client.post(
        f"/api/v1/farms/{farm_id}/alerts/events/{alert['id']}/resolve", json={"reason": "ไปเปิดเองแล้ว"}, headers=headers
    )
    assert (closed.status_code, closed.json()["rule_id"]) == (200, None)
    await run_at(bangkok(4, 6, 20))
    assert await bell(client) == []
    await run_at(bangkok(5, 6))
    await no_ack_at(bangkok(5, 6, 1))
    (second,) = await bell(client)
    assert second["id"] != alert["id"] and "วันที่ 5 ม.ค." in second["message"]
    assert len(sent_relay_messages) == 2  # An alert never makes the pump start again.


@pytest.mark.parametrize("cause, reason", [
    ("missed", MISSED_REASON),
    ("broker", "ส่งคำสั่งไปไม่ถึงอุปกรณ์"),
    ("rejected", "วาล์วค้าง"),
    ("mismatch", "สั่งเปิดแล้ว แต่อุปกรณ์แจ้งว่ายังปิดอยู่"),
])
async def test_every_kind_of_failed_start_rings_the_bell(client, run_at, monkeypatch, sent_relay_messages, cause, reason):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    await backdate((await add(client, farm_id, ch1, headers)).json()["id"], bangkok(4, 0))

    async def refuse(topic, payload):
        raise ConnectionRefusedError

    if cause == "broker":
        monkeypatch.setattr("app.domains.operations.relay_dispatch.publish_relay_message", refuse)
    await run_at(bangkok(4, 6, 6) if cause == "missed" else bangkok(4, 6))
    if cause in ("rejected", "mismatch"):
        refused = {"accepted": False, "error_code": "VALVE_STUCK", "message": reason} if cause == "rejected" else {}
        await device_ack(ch1, str((await commands())[0].id), reported="OFF", **refused)
        await run_at(bangkok(4, 6, 0, 10))
    (alert,) = await bell(client)
    assert reason in alert["message"]


async def test_a_late_answer_closes_the_alert(client, run_at, no_ack_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    await backdate((await add(client, farm_id, ch1, headers)).json()["id"], bangkok(4, 0))
    await run_at(bangkok(4, 6))
    await no_ack_at(bangkok(4, 6, 0, 30))
    assert len(await bell(client)) == 1

    await device_ack(ch1, str((await commands())[0].id), at=bangkok(4, 6, 0, 35).astimezone(timezone.utc))
    await run_at(bangkok(4, 6, 0, 40))
    assert await bell(client) == []
    (alert,) = await alerts(client, farm_id)
    assert (alert["state"], alert["resolve_reason"]) == ("RESOLVED", "อุปกรณ์ยืนยันแล้วว่าเปิดในรอบนี้ แต่ตอบกลับช้า")


async def test_a_missed_run_stays_until_someone_has_seen_it(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    await backdate((await add(client, farm_id, ch1, headers)).json()["id"], bangkok(4, 0))
    await run_at(bangkok(4, 6, 6))
    await run_at(bangkok(5, 6))
    await device_ack(ch1, str((await commands())[0].id), at=bangkok(5, 6, 0, 1).astimezone(timezone.utc))
    await run_at(bangkok(5, 6, 0, 10))
    (alert,) = await bell(client)  # Today's run is fine, but yesterday the trees got no water.
    assert (alert["state"], "วันที่ 4 ม.ค." in alert["message"]) == ("OPEN", True)

    seen = await client.post(
        f"/api/v1/farms/{farm_id}/alerts/events/{alert['id']}/acknowledge", json={}, headers=headers
    )
    assert (seen.status_code, seen.json()["state"]) == (200, "ACKNOWLEDGED")
    await run_at(bangkok(5, 6, 0, 20))
    assert await bell(client) == []
    (alert,) = await alerts(client, farm_id)
    assert (alert["state"], alert["resolve_reason"]) == ("RESOLVED", "เปิดตามเวลาได้แล้ว เมื่อ 06:00 น. วันที่ 5 ม.ค.")


async def test_a_good_run_never_rings_the_bell(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    await backdate((await add(client, farm_id, ch1, headers)).json()["id"], bangkok(4, 0))
    await run_at(bangkok(4, 6))
    await device_ack(ch1, str((await commands())[0].id), at=bangkok(4, 6, 0, 1).astimezone(timezone.utc))
    await run_at(bangkok(4, 6, 0, 10))
    stop = await send(client, farm_id, ch1, headers, state="OFF")
    assert stop.status_code == 202, stop.text
    await device_ack(ch1, stop.json()["id"], reported="OFF", at=bangkok(4, 6, 20).astimezone(timezone.utc))
    await run_at(bangkok(4, 6, 40))
    assert await alerts(client, farm_id) == []


async def test_the_alert_survives_its_schedule_and_stays_in_the_farm(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    schedule = (await add(client, farm_id, ch1, headers)).json()
    await backdate(schedule["id"], bangkok(4, 0))
    await run_at(bangkok(4, 6, 6))
    deleted = await client.delete(
        f"/api/v1/farms/{farm_id}/relays/{ch1['id']}/schedules/{schedule['id']}", headers=headers
    )
    assert deleted.status_code == 204
    await run_at(bangkok(4, 6, 7))
    assert len(await bell(client)) == 1
    summary = await client.get(f"/api/v1/farms/{farm_id}/reports/summary?period=daily")
    assert summary.status_code == 200, summary.text

    tenant_id = (await client.get(f"/api/v1/farms/{farm_id}")).json()["tenant_id"]
    client.cookies.clear()
    other = await register_tenant_colleague(
        client, tenant_id, email="other@example.com", name="Other", farm_name="Other Farm"
    )
    client.cookies.clear()
    await login(client, email=other["email"])
    assert await bell(client) == []
    async with SessionLocal() as db:
        assert len((await db.scalars(select(AlertEvent))).all()) == 1


async def test_only_farm_managers_change_schedules(client):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    schedule = (await add(client, farm_id, ch1, headers)).json()
    tenant_id = (await client.get(f"/api/v1/farms/{farm_id}")).json()["tenant_id"]
    client.cookies.clear()
    worker = await register_tenant_colleague(
        client, tenant_id, email="worker@example.com", name="Worker", farm_name="Worker Farm"
    )
    url = f"/api/v1/farms/{farm_id}/relays/{ch1['id']}/schedules/{schedule['id']}"
    body = {"start_time": "07:00", "end_time": "07:30", "days": [0], "enabled": True}

    async def attempts(expected):
        client.cookies.clear()
        worker_headers = mutation_headers((await login(client, email=worker["email"])).json()["csrf_token"])
        assert (await add(client, farm_id, ch1, worker_headers, start_time="08:00", end_time="09:00")).status_code == expected
        assert (await client.put(url, json=body, headers=worker_headers)).status_code == expected
        assert (await client.delete(url, headers=worker_headers)).status_code == expected

    await attempts(404)
    client.cookies.clear()
    owner = mutation_headers((await login(client)).json()["csrf_token"])
    added = await client.post(
        f"/api/v1/farms/{farm_id}/memberships", json={"email": worker["email"], "role": "MEMBER"}, headers=owner
    )
    assert added.status_code == 201
    await attempts(403)
    assert (await relay(client, farm_id, ch1))["schedules"][0]["start_time"] == "06:00"


@pytest.mark.parametrize("method, path", [
    ("POST", "/schedules"), ("PUT", "/schedules/{other}"), ("DELETE", "/schedules/{other}"),
])
async def test_schedule_changes_require_csrf(client, method, path):
    farm_id, _, (ch1, *_) = await set_up_station(client)
    response = await client.request(
        method, f"/api/v1/farms/{farm_id}/relays/{ch1['id']}" + path.format(other=uuid4()), json={}
    )
    assert (response.status_code, response.json()["code"]) == (403, "CSRF_INVALID")
