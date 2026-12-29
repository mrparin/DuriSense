"""Pumps that should be off but are not confirmed off, run through the ingestor's real entry point."""

from datetime import datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.domains.identity.models import User
from app.domains.operations.models import RelayChannel, RelayCommandState
from app.domains.operations.relay_dispatch import create_relay_command
from app.domains.operations.relay_reports import apply_relay_state
from app.domains.registry.models import Device, DeviceStatus

from .test_ingestor import ingestor  # noqa: F401
from .test_operations import device_ack, set_up_station
from .test_relay_schedules import add, alerts, backdate, bell, commands

SIX = datetime(2027, 1, 4, 6, tzinfo=ZoneInfo("Asia/Bangkok"))


def after(minutes=0, seconds=0):
    return SIX + timedelta(minutes=minutes, seconds=seconds)


@pytest.fixture
def run_at(ingestor, monkeypatch, caplog):  # noqa: F811
    """One round of everything the ingestor does by itself, at the given moment."""
    async def run(moment):
        monkeypatch.setattr(ingestor, "now_utc", lambda: moment.astimezone(timezone.utc))
        await ingestor.run_maintenance_once(moment)
        await ingestor.run_schedules_once()
        broken = [record.getMessage() for record in caplog.records if record.exc_info and record.name == "durisense-ingestor"]
        assert broken == []  # It logs a failed check and goes on, so a test would not notice.
    return run


async def order(channel, state, at, *, minutes=None):
    """A command as the page or a schedule sends it. Returns its id."""
    async with SessionLocal() as db:
        issued = await create_relay_command(
            db, await db.get(RelayChannel, UUID(channel["id"])),
            target_state=state, duration_seconds=minutes and minutes * 60,
            issued_by_id=await db.scalar(select(User.id).limit(1)), origin="test", now=at.astimezone(timezone.utc),
        )
        await db.commit()
        return str(issued.command.id)


async def device_says(channel, state, at):
    async with SessionLocal() as db:
        await apply_relay_state(
            db, station_id=UUID(channel["station_id"]), states={channel["channel_number"]: state},
            received_at=at.astimezone(timezone.utc),
        )
        await db.commit()


async def run_confirmed(channel, at, *, minutes=30):
    """Switched on by order, and the device has said so."""
    command_id = await order(channel, "ON", at, minutes=minutes)
    await device_ack(channel, command_id, at=at.astimezone(timezone.utc))
    return command_id


async def test_a_run_whose_end_is_not_reported_rings_the_bell_once(client, run_at):
    farm_id, _, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX)
    await run_at(after(31, 59))
    assert await bell(client) == []  # The report of the device may still be on its way.

    await run_at(after(32))
    await run_at(after(32, 10))
    (alert,) = await bell(client)
    assert (alert["severity"], alert["state"], alert["rule_id"]) == ("CRITICAL", "OPEN", None)
    assert (alert["station_id"], alert["plot_id"]) == (ch1["station_id"], ch1["plot_id"])
    assert alert["title"] == f"{ch1['display_name']} ยังไม่ยืนยันว่าปิดแล้ว"
    assert alert["message"] == (
        "สถานี ZoneA: ครบเวลาเปิดเมื่อ 06:30 น. วันที่ 4 ม.ค. แต่อุปกรณ์ยังไม่แจ้งว่าปิดแล้ว "
        "กรุณาตรวจดูที่สวนว่าปั๊มหรือวาล์วปิดแล้วหรือไม่"
    )

    await device_says(ch1, "OFF", after(45))
    await run_at(after(45, 10))
    assert await bell(client) == []
    (alert,) = await alerts(client, farm_id)
    assert (alert["state"], alert["resolve_reason"]) == (
        "RESOLVED", "อุปกรณ์ยืนยันว่าปิดแล้ว เมื่อ 06:45 น. วันที่ 4 ม.ค."
    )


async def test_a_device_that_says_it_is_still_on(client, run_at):
    _, _, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX)
    await device_says(ch1, "ON", after(31))
    await run_at(after(32))
    (alert,) = await bell(client)
    assert "06:30 น. วันที่ 4 ม.ค. แต่อุปกรณ์แจ้งว่ายังเปิดอยู่" in alert["message"]


@pytest.mark.parametrize("said_off", [after(10), after(29, 57), after(30, 1), after(31, 50)])
async def test_a_run_that_ends_never_rings_the_bell(client, run_at, said_off):
    farm_id, _, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX)
    await device_says(ch1, "OFF", said_off)
    await run_at(after(40))
    assert await alerts(client, farm_id) == []


async def test_the_end_of_a_schedule_is_watched_as_well(client, run_at, sent_relay_messages):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    await backdate((await add(client, farm_id, ch1, headers)).json()["id"], after(-60))
    await run_at(SIX)
    await device_ack(ch1, str((await commands())[0].id), at=SIX.astimezone(timezone.utc))
    await run_at(after(20))
    assert await bell(client) == []
    await run_at(after(32))
    (alert,) = await bell(client)
    assert alert["title"].endswith("ยังไม่ยืนยันว่าปิดแล้ว")
    assert len(sent_relay_messages) == 1  # An alert never sends anything to the pump.


@pytest.mark.parametrize("answer, reason", [
    (None, "อุปกรณ์ไม่ตอบกลับในเวลาที่กำหนด"),
    ({"accepted": False, "error_code": "VALVE_STUCK", "message": "วาล์วค้าง"}, "วาล์วค้าง"),
    ({}, "สั่งปิดแล้ว แต่อุปกรณ์แจ้งว่ายังเปิดอยู่"),
])
async def test_an_order_to_switch_off_that_is_not_carried_out(client, run_at, answer, reason):
    _, _, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX, minutes=None)
    stop = await order(ch1, "OFF", after(5))
    if answer is not None:
        await device_ack(ch1, stop, reported="ON", at=after(5, 1).astimezone(timezone.utc), **answer)
    await run_at(after(6, 59))
    assert await bell(client) == []
    await run_at(after(7))
    (alert,) = await bell(client)
    assert alert["message"].startswith(f"สถานี ZoneA: สั่งปิดเมื่อ 06:05 น. วันที่ 4 ม.ค. สาเหตุ: {reason} ")

    # Pressing the button again does not add a second alert, and the answer closes the first one.
    again = await order(ch1, "OFF", after(8))
    await run_at(after(11))
    assert [item["id"] for item in await bell(client)] == [alert["id"]]
    await device_ack(ch1, again, reported="OFF", at=after(12).astimezone(timezone.utc))
    await run_at(after(12, 10))
    assert await bell(client) == []


async def test_a_report_settles_an_order_without_an_answer(client, run_at):
    farm_id, _, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX, minutes=None)
    await order(ch1, "OFF", after(5))
    await device_says(ch1, "OFF", after(5, 40))
    await run_at(after(10))
    assert await alerts(client, farm_id) == []


async def test_a_pump_that_may_have_started_is_not_taken_for_off(client, run_at):
    """Neither the start nor the stop was answered, so "off" is what the device said before both."""
    _, _, (ch1, *_) = await set_up_station(client)
    await order(ch1, "ON", SIX)
    await run_at(after(1))
    assert await bell(client) == []
    await order(ch1, "OFF", after(2))
    await run_at(after(4))
    assert len(await bell(client)) == 1


async def test_a_run_without_an_answer_ends_as_well(client, run_at):
    _, _, (ch1, *_) = await set_up_station(client)
    await order(ch1, "ON", SIX, minutes=10)
    await run_at(after(1))
    assert (await commands())[0].state == RelayCommandState.TIMEOUT
    await device_says(ch1, "ON", after(1, 30))  # The answer was lost, but it did switch on.
    await run_at(after(12))  # It could have started until 15 seconds after the order.
    assert await bell(client) == []
    await run_at(after(12, 15))
    assert len(await bell(client)) == 1


async def test_a_pump_without_an_end_may_stay_on(client, run_at):
    farm_id, _, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX, minutes=None)
    await run_at(after(24 * 60))
    assert await alerts(client, farm_id) == []


async def test_a_new_order_decides_when_the_pump_has_to_be_off(client, run_at):
    farm_id, _, (ch1, ch2, *_) = await set_up_station(client)
    for channel in (ch1, ch2):
        await run_confirmed(channel, SIX)
    # Extended to 07:20 on the first channel; refused on the second one, so its first end still counts.
    await run_confirmed(ch1, after(20), minutes=60)
    refused = await order(ch2, "ON", after(20), minutes=60)
    await device_ack(ch2, refused, accepted=False, message="ไม่รับ", at=after(20).astimezone(timezone.utc))
    await run_at(after(32))
    (alert,) = await bell(client)
    assert alert["title"].startswith(ch2["display_name"]) and "06:30 น." in alert["message"]

    await run_confirmed(ch2, after(40))
    await run_at(after(40, 10))
    (alert,) = await alerts(client, farm_id)
    assert (alert["state"], alert["resolve_reason"]) == ("RESOLVED", "มีการสั่งเปิดใหม่แล้ว เมื่อ 06:40 น. วันที่ 4 ม.ค.")


async def test_an_alert_closed_by_hand_comes_back_only_for_the_next_stop(client, run_at):
    farm_id, headers, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX)
    await run_at(after(32))
    (alert,) = await bell(client)
    closed = await client.post(
        f"/api/v1/farms/{farm_id}/alerts/events/{alert['id']}/resolve", json={"reason": "ไปปิดเองแล้ว"}, headers=headers
    )
    assert closed.status_code == 200, closed.text
    await run_at(after(50))
    assert await bell(client) == []

    await order(ch1, "OFF", after(60))
    await run_at(after(62))
    (second,) = await bell(client)
    assert second["id"] != alert["id"] and "สั่งปิดเมื่อ 07:00 น." in second["message"]


@pytest.mark.parametrize("by_order", [True, False])
async def test_switched_on_at_the_board_after_it_was_off(client, run_at, by_order):
    farm_id, _, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX)
    if by_order:
        stop = await order(ch1, "OFF", after(20))
        await device_ack(ch1, stop, reported="OFF", at=after(20).astimezone(timezone.utc))
    else:
        await device_says(ch1, "OFF", after(30))
    await device_says(ch1, "ON", after(50))
    await run_at(after(60))
    assert await alerts(client, farm_id) == []


async def test_a_station_out_of_use_opens_no_alert(client, run_at):
    farm_id, _, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX)
    async with SessionLocal() as db:
        (await db.get(Device, UUID(ch1["station_id"]))).status = DeviceStatus.DECOMMISSIONED
        await db.commit()
    await run_at(after(40))
    assert await alerts(client, farm_id) == []


async def test_a_problem_with_starts_does_not_hide_a_pump_that_stays_on(client, ingestor, monkeypatch):  # noqa: F811
    _, _, (ch1, *_) = await set_up_station(client)
    await run_confirmed(ch1, SIX)

    async def report_last_runs(db, now):
        raise RuntimeError

    monkeypatch.setattr(ingestor, "report_last_runs", report_last_runs)
    monkeypatch.setattr(ingestor, "now_utc", lambda: after(32).astimezone(timezone.utc))
    await ingestor.run_schedules_once()
    assert len(await bell(client)) == 1
