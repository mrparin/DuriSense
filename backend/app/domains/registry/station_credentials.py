"""Passwords weather stations use at the MQTT broker.

Shared by the API, the simulator and the mqtt-access service, so it must not depend on the web layer.
"""

import base64
from datetime import datetime, timezone
import hashlib
import os
import secrets
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.registry.models import Device, DeviceCredential

# Mosquitto's own default. More rounds only help against guessing, and these passwords are 256 random bits.
HASH_ROUNDS = 101


def broker_password_hash(password: str, salt: bytes | None = None) -> str:
    """The form Mosquitto checks passwords against (`$7$`: PBKDF2 with SHA-512)."""
    salt = salt or os.urandom(12)
    digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, HASH_ROUNDS)
    return f"$7${HASH_ROUNDS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


async def lock_station(db: AsyncSession, station_id: UUID) -> None:
    """Two passwords issued at the same moment must not both stay valid."""
    await db.execute(select(Device.id).where(Device.id == station_id).with_for_update())


async def active_credential(db: AsyncSession, station_id: UUID) -> DeviceCredential | None:
    return await db.scalar(
        select(DeviceCredential).where(DeviceCredential.device_id == station_id, DeviceCredential.revoked_at.is_(None))
    )


async def only_simulated(db: AsyncSession, farm_id: UUID, station_id: UUID | None = None) -> bool:
    """Whether the simulator speaks for every station of the farm that can connect, and for this one if given.

    A real board uses a password made by a person. The simulator makes its own, so no real board can hear a command to it.
    """
    made_by = {
        device_id: issued_by for device_id, issued_by in await db.execute(
            select(DeviceCredential.device_id, DeviceCredential.issued_by).join(Device, Device.id == DeviceCredential.device_id)
            .where(Device.farm_id == farm_id, DeviceCredential.revoked_at.is_(None))
        )
    }
    return bool(made_by) and not any(made_by.values()) and (station_id is None or station_id in made_by)


async def revoke_station_credential(db: AsyncSession, station_id: UUID) -> None:
    await db.execute(
        update(DeviceCredential)
        .where(DeviceCredential.device_id == station_id, DeviceCredential.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )


async def issue_station_credential(
    db: AsyncSession, station_id: UUID, issued_by: UUID | None
) -> tuple[DeviceCredential, str]:
    """Replace the station's password. The password itself is only returned here; the database keeps its hash."""
    await lock_station(db, station_id)
    await revoke_station_credential(db, station_id)
    password = secrets.token_urlsafe(32)
    credential = DeviceCredential(
        device_id=station_id,
        secret_hash=broker_password_hash(password),
        issued_by=issued_by,
        created_at=datetime.now(timezone.utc),
    )
    db.add(credential)
    await db.flush()
    return credential, password
