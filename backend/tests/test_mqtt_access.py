"""Accounts and permissions handed to the MQTT broker, and who may create or withdraw a station's password."""

import base64
import hashlib
import importlib.util
from uuid import uuid4

import pytest
from pydantic import ValidationError
from cryptography import x509
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import SessionLocal
from app.domains.registry.models import Device, DeviceCredential
from app.domains.registry.station_credentials import active_credential, broker_password_hash

from .conftest import sessions_of
from .test_auth import REGISTRATION
from .test_ingestor import SERVICES_DIR, add_station, set_up_farm
from .test_simulator import simulator  # noqa: F401


access_sessions = sessions_of("mqtt_access")


@pytest.fixture(scope="module")
def access():
    spec = importlib.util.spec_from_file_location("mqtt_access", SERVICES_DIR / "mqtt-access" / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def owners(access, monkeypatch):
    """The container gives the broker's files to the broker's user; tests may not."""
    monkeypatch.setattr(access.os, "chown", lambda *_: None, raising=False)


async def broker_files(access, folder):
    async with access_sessions() as db:
        stations = await access.stations_with_password(db)
    changed = access.write_broker_files(folder, stations, "192.168.1.20")
    passwords = dict(line.split(":", 1) for line in (folder / "broker" / "passwd").read_text("utf-8").splitlines())
    permissions = {}
    for block in (folder / "broker" / "acl").read_text("utf-8").strip().split("\n\n"):
        user, *topics = block.splitlines()
        permissions[user.removeprefix("user ")] = [topic.removeprefix("topic ") for topic in topics]
    return changed, passwords, permissions


def password_matches(stored: str, password: str) -> bool:
    _, kind, rounds, salt, digest = stored.split("$")
    computed = hashlib.pbkdf2_hmac("sha512", password.encode(), base64.b64decode(salt), int(rounds))
    return kind == "7" and base64.b64decode(digest) == computed


async def create_password(client, headers, station_id):
    response = await client.post(f"/api/v1/weather-stations/{station_id}/credentials", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def test_station_gets_its_own_topics_only_while_its_password_is_valid(client, access, owners, tmp_path):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "A", "A")
    await add_station(client, headers, farm, "B", "B")  # no password: must not appear anywhere
    station_id = site["station"]["id"]

    changed, passwords, permissions = await broker_files(access, tmp_path)
    assert changed
    assert set(passwords) == set(permissions) == {"durisense-api", "durisense-ingestor"}
    assert permissions["durisense-api"] == ["write durian/+/+/+/+/relay/command"]

    first = await create_password(client, headers, station_id)
    assert (first["username"], first["topic_prefix"]) == (station_id, site["topic"])
    _, passwords, permissions = await broker_files(access, tmp_path)
    assert password_matches(passwords[station_id], first["secret"])
    prefix = f"durian/{farm['tenant_id']}/{farm['id']}/+/WS-A"
    assert set(permissions[station_id]) == {
        f"write {prefix}/weather", f"write {prefix}/soil/+", f"write {prefix}/status", f"write {prefix}/event",
        f"write {prefix}/relay/command_ack", f"write {prefix}/relay/state", f"read {prefix}/relay/command",
    }
    assert (await broker_files(access, tmp_path))[0] is False  # nothing new, so the broker is left alone

    second = await create_password(client, headers, station_id)
    changed, passwords, _ = await broker_files(access, tmp_path)
    assert changed
    assert password_matches(passwords[station_id], second["secret"])
    assert not password_matches(passwords[station_id], first["secret"])

    async def shown_date():
        devices = (await client.get("/api/v1/devices", params={"farm_id": farm["id"]})).json()
        return {item["device_code"]: item["credential_created_at"] is not None for item in devices}

    assert await shown_date() == {"WS-A": True, "WS-B": False, "SOIL-A": False, "SOIL-B": False}
    url = f"/api/v1/weather-stations/{station_id}/credentials"
    assert (await client.delete(url, headers=headers)).status_code == 200
    assert not any((await shown_date()).values())
    assert (await client.delete(url, headers=headers)).json()["code"] == "CREDENTIAL_NOT_FOUND"
    assert station_id not in (await broker_files(access, tmp_path))[1]

    await create_password(client, headers, station_id)
    await client.request("DELETE", f"/api/v1/devices/{station_id}", json={"reason": "ชำรุด"}, headers=headers)
    assert station_id not in (await broker_files(access, tmp_path))[1]


async def test_other_people_cannot_touch_a_station_password(client):
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "A", "A")
    url = f"/api/v1/weather-stations/{site['station']['id']}/credentials"
    await create_password(client, headers, site["station"]["id"])
    _, foreign = await set_up_farm(client, {**REGISTRATION, "email": "other@example.com", "tenant_name": "Other", "farm_name": "Other"})
    assert (await client.post(url, headers=foreign)).status_code == 404
    assert (await client.delete(url, headers=foreign)).status_code == 404
    async with SessionLocal() as db:
        assert (await db.scalars(select(DeviceCredential.revoked_at))).all() == [None]


def test_code_that_would_widen_permissions_gets_no_access(access):
    class Station:
        def __init__(self, code):
            self.id, self.tenant_id, self.farm_id = uuid4(), "t", "f"
            self.device_code, self.secret_hash = code, broker_password_hash("x")

    unsafe = [Station(code) for code in ("+", "#", "A/B", "A\ntopic readwrite #", "A B")]
    thai = Station("WS-สวน-01")
    passwords, permissions = access.render_accounts({}, [*unsafe, thai])
    assert passwords.decode().split(":")[0] == str(thai.id) and passwords.count(b"\n") == 1
    assert "read durian/t/f/+/WS-สวน-01/relay/command" in permissions.decode()
    assert "readwrite" not in permissions.decode()


def test_the_orchard_bridge_may_only_report_values_of_its_station(access):
    account = access.bridge_account(" durian/t/f/plot-1/WS-004/ ")
    assert account == {"durisense-bridge": ("write durian/t/f/+/WS-004/weather", "write durian/t/f/+/WS-004/soil/+")}
    assert "durisense-bridge" not in access.SERVICE_TOPICS  # only where it is asked for
    for topic in ("", "durian/t/f/WS-004", "durian/t/f/p/WS-004/weather", "durian/t/f/p/+", "durian/#/f/p/WS-004", "farm/t/f/p/WS-004", "durian//f/p/WS-004", "durian/t/f/p/a\ntopic write #"):
        assert access.bridge_account(topic) == {}


def test_broker_certificate_follows_the_public_address(access, owners, tmp_path):
    def names():
        certificate = x509.load_pem_x509_certificate((tmp_path / "broker" / "server.crt").read_bytes())
        ca = x509.load_pem_x509_certificate((tmp_path / "services" / "ca.crt").read_bytes())
        certificate.verify_directly_issued_by(ca)
        san = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        return certificate.serial_number, [str(name.value) for name in san]

    assert access.write_broker_files(tmp_path, [], "mqtt.example.com")
    serial, listed = names()
    assert listed == ["mosquitto", "localhost", "127.0.0.1", "mqtt.example.com"]
    assert not access.write_broker_files(tmp_path, [], "mqtt.example.com")
    assert names()[0] == serial
    ca = (tmp_path / "services" / "ca.crt").read_bytes()
    assert access.write_broker_files(tmp_path, [], "192.168.1.20")
    assert names()[1][-1] == "192.168.1.20"
    assert (tmp_path / "services" / "ca.crt").read_bytes() == ca  # stations keep trusting the broker

    (tmp_path / "ca" / "ca.key").unlink()  # a lost signing key means a new authority and a new certificate
    assert access.write_broker_files(tmp_path, [], "192.168.1.20")
    names()


async def test_simulator_stands_back_for_a_real_board(client, simulator, monkeypatch):  # noqa: F811
    boards = []

    class Board:
        def __init__(self, station, credential_id, password):
            self.credential_id, self.open = credential_id, True
            boards.append(self)

        def close(self):
            self.open = False

    monkeypatch.setattr(simulator, "SimulatedStation", Board)
    farm, headers = await set_up_farm(client)
    site = await add_station(client, headers, farm, "A", "A")
    station_id = site["station"]["id"]
    connected = {}

    async def connect():
        async with simulator.SessionLocal() as db:
            station = await db.scalar(select(Device).where(Device.device_code == "WS-A"))
            board = await simulator.connect_station(db, station, connected)
            credential = await active_credential(db, station.id)
            return board, credential

    board, credential = await connect()
    assert credential.issued_by is None and board.credential_id == credential.id
    assert (await connect())[0] is board

    await create_password(client, headers, station_id)
    assert (await connect())[0] is None and not board.open
    board, credential = await connect()
    assert board is None and credential.issued_by is not None  # the real password is left alone

    await client.delete(f"/api/v1/weather-stations/{station_id}/credentials", headers=headers)
    board, credential = await connect()
    assert board.open and credential.issued_by is None

    connected.clear()  # after a restart the simulator no longer knows its password and makes a new one
    replacement, _ = await connect()
    assert replacement.credential_id != board.credential_id
    assert len(boards) == 3


def test_production_needs_a_broker_account():
    production = {
        "environment": "production", "expose_dev_tokens": False, "social_simulated": False, "secret_key": "k" * 40,
        "smtp_host": "mail", "smtp_from_email": "a@example.com",
    }
    with pytest.raises(ValidationError, match="MQTT account"):
        Settings(**production)
    Settings(**production, mqtt_username="durisense-api", mqtt_password_file="/run/p", mqtt_ca_file="/run/ca.crt")
