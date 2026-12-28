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
