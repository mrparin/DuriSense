"""Keep the broker's accounts, permissions and certificates in step with the database.

The broker cannot read the database, so this service writes the files it needs. `version` changes last, and
infrastructure/mosquitto/run.sh makes the broker reload when it does.
"""

import asyncio
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import logging
import os
from pathlib import Path
import re
import secrets

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Ensure identity models are loaded in SQLAlchemy metadata
from app.domains.identity import models as identity_models  # noqa: F401
from app.domains.registry.models import Device, DeviceCredential, DeviceStatus
from app.domains.registry.station_credentials import broker_password_hash

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("durisense-mqtt-access")

DATABASE_URL = os.environ.get("DURISENSE_DATABASE_URL", "postgresql+asyncpg://durisense:change-me@db:5432/durisense")
PUBLIC_HOST = os.environ.get("DURISENSE_MQTT_PUBLIC_HOST", "localhost")
FILES = Path(os.environ.get("DURISENSE_MQTT_FILES", "/mqtt"))
SYNC_INTERVAL_SECONDS = 2
RETRY_INTERVAL_SECONDS = 10
LAST_SYNC = Path("/tmp/last-sync")  # watched by the container health check

BROKER_UID = 1883  # user `mosquitto` in the broker image
CA_DAYS = 3650
SERVER_CERTIFICATE_DAYS = 730
RENEW_BEFORE = timedelta(days=30)

SERVICE_TOPICS = {
    "durisense-api": ("write durian/+/+/+/+/relay/command",),
    # Also runs the relay schedules, so it sends commands too.
    "durisense-ingestor": ("read durian/#", "write durian/+/+/+/+/relay/command"),
}
STATION_REPORTS = ("weather", "soil/+", "status", "event", "relay/command_ack", "relay/state")
# These would widen a permission or start a new line. Registration refuses them; this is the last check.
UNSAFE_IN_TOPIC = re.compile(r"[+#/\s\x00-\x1f]")


def bridge_account(topic: str) -> dict[str, tuple[str, ...]]:
    """The account of services/orchard-bridge: it may only report the values of the one station in `topic`."""
    place = topic.strip().strip("/").split("/")
    if place == [""]:
        return {}
    if len(place) != 5 or place[0] != "durian" or any(not part or UNSAFE_IN_TOPIC.search(part) for part in place):
        logger.error("The orchard bridge has no access: DURISENSE_BRIDGE_TOPIC is not the topic of a station")
        return {}
    prefix = f"durian/{place[1]}/{place[2]}/+/{place[4]}"
    return {"durisense-bridge": (f"write {prefix}/weather", f"write {prefix}/soil/+")}


SERVICE_TOPICS |= bridge_account(os.environ.get("DURISENSE_BRIDGE_TOPIC", ""))


def replace_file(path: Path, content: bytes, *, mode: int, owner: int | None = None) -> None:
    temporary = path.with_name(f".{path.name}")
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb") as file:
        file.write(content)
    if owner is not None:
        os.chown(temporary, owner, owner)
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def private_key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def certificate_builder(name: str, days: int) -> x509.CertificateBuilder:
    now = datetime.now(timezone.utc)
    return (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=days))
    )


def key_usage(*, signs_certificates: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=not signs_certificates, key_cert_sign=signs_certificates, crl_sign=signs_certificates,
        content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False,
        encipher_only=False, decipher_only=False,
    )


def load_or_create_ca(files: Path) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key_path, certificate_path = files / "ca" / "ca.key", files / "ca" / "ca.crt"
    if key_path.exists() and certificate_path.exists():
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        return key, x509.load_pem_x509_certificate(certificate_path.read_bytes())
    key = ec.generate_private_key(ec.SECP256R1())
    builder = certificate_builder("DuriSense MQTT CA", CA_DAYS)
    certificate = (
        builder.issuer_name(builder._subject_name)
        .public_key(key.public_key())
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(key_usage(signs_certificates=True), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    replace_file(key_path, private_key_pem(key), mode=0o600)
    replace_file(certificate_path, certificate.public_bytes(serialization.Encoding.PEM), mode=0o644)
    logger.info("Created the certificate authority for the broker")
    return key, certificate


def server_names(public_host: str) -> list[x509.GeneralName]:
    names: list[x509.GeneralName] = []
    for host in dict.fromkeys(["mosquitto", "localhost", "127.0.0.1", public_host]):
        try:
            names.append(x509.IPAddress(ipaddress.ip_address(host)))
        except ValueError:
            names.append(x509.DNSName(host))
    return names


def certificate_is_usable(path: Path, ca: x509.Certificate, names: list[x509.GeneralName]) -> bool:
    if not path.exists():
        return False
    certificate = x509.load_pem_x509_certificate(path.read_bytes())
    if certificate.not_valid_after_utc - datetime.now(timezone.utc) < RENEW_BEFORE:
        return False
    if certificate.issuer != ca.subject or certificate.extensions.get_extension_for_class(
        x509.AuthorityKeyIdentifier
    ).value.key_identifier != ca.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest:
        return False
    return list(certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value) == names


def ensure_certificates(files: Path, public_host: str) -> None:
    ca_key, ca = load_or_create_ca(files)
    ca_pem = ca.public_bytes(serialization.Encoding.PEM)
    shared_ca = files / "services" / "ca.crt"
    if not shared_ca.exists() or shared_ca.read_bytes() != ca_pem:
        replace_file(shared_ca, ca_pem, mode=0o644)

    certificate_path, key_path = files / "broker" / "server.crt", files / "broker" / "server.key"
    names = server_names(public_host)
    if key_path.exists() and certificate_is_usable(certificate_path, ca, names):
        return
    key = ec.generate_private_key(ec.SECP256R1())
    ca_identifier = ca.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value
    certificate = (
        certificate_builder("DuriSense MQTT broker", SERVER_CERTIFICATE_DAYS)
        .issuer_name(ca.subject)
        .public_key(key.public_key())
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(key_usage(signs_certificates=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ca_identifier), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    replace_file(key_path, private_key_pem(key), mode=0o600, owner=BROKER_UID)
    replace_file(certificate_path, certificate.public_bytes(serialization.Encoding.PEM), mode=0o644, owner=BROKER_UID)
    logger.info(f"Issued a broker certificate for {', '.join(str(name.value) for name in names)}")


def service_accounts(files: Path) -> dict[str, str]:
    """User name -> password hash. A password that is missing is created."""
    accounts = {}
    for name in SERVICE_TOPICS:
        path = files / "services" / f"{name}.password"
        if not path.exists():
            replace_file(path, secrets.token_urlsafe(32).encode(), mode=0o444)
        password = path.read_text().strip()
        # A fixed salt keeps the file the same between runs; the password is random, so nothing is lost.
        accounts[name] = broker_password_hash(password, salt=hashlib.sha256(password.encode()).digest()[:12])
    return accounts


def station_topics(tenant_id, farm_id, device_code: str) -> list[str]:
    """The plot is left open: a station keeps its password when it moves to another plot."""
    prefix = f"durian/{tenant_id}/{farm_id}/+/{device_code}"
    return [*(f"write {prefix}/{report}" for report in STATION_REPORTS), f"read {prefix}/relay/command"]


def render_accounts(services: dict[str, str], stations: Iterable) -> tuple[bytes, bytes]:
    """The broker's password file and permission file. What is not listed is refused."""
    passwords = [f"{name}:{password_hash}" for name, password_hash in services.items()]
    permissions = {name: list(SERVICE_TOPICS[name]) for name in services}
    for station in stations:
        if UNSAFE_IN_TOPIC.search(station.device_code):
            logger.error(f"Station {station.id} has no access: its code cannot be used in a topic")
            continue
        passwords.append(f"{station.id}:{station.secret_hash}")
        permissions[str(station.id)] = station_topics(station.tenant_id, station.farm_id, station.device_code)
    blocks = ["\n".join([f"user {name}", *(f"topic {topic}" for topic in topics)]) for name, topics in permissions.items()]
    return ("\n".join(passwords) + "\n").encode(), ("\n\n".join(blocks) + "\n").encode()


def write_broker_files(files: Path, stations: Iterable, public_host: str) -> bool:
    """True when something changed and the broker has to reload."""
    for name in ("broker", "services", "ca"):
        (files / name).mkdir(parents=True, exist_ok=True)
    ensure_certificates(files, public_host)
    passwords, permissions = render_accounts(service_accounts(files), stations)
    broker = files / "broker"
    version = hashlib.sha256(b"\0".join([
        passwords, permissions, (broker / "server.crt").read_bytes(), (broker / "server.key").read_bytes(),
    ])).hexdigest().encode()
    if (broker / "version").exists() and (broker / "version").read_bytes() == version:
        return False
    replace_file(broker / "passwd", passwords, mode=0o600, owner=BROKER_UID)
    replace_file(broker / "acl", permissions, mode=0o600, owner=BROKER_UID)
    replace_file(broker / "version", version, mode=0o644, owner=BROKER_UID)
    return True


async def stations_with_password(db: AsyncSession) -> list:
    return (await db.execute(
        select(Device.id, Device.tenant_id, Device.farm_id, Device.device_code, DeviceCredential.secret_hash)
        .join(DeviceCredential, DeviceCredential.device_id == Device.id)
        .where(DeviceCredential.revoked_at.is_(None), Device.status == DeviceStatus.ACTIVE)
        .order_by(Device.id)
    )).all()


async def main():
    engine = create_async_engine(DATABASE_URL)
    sessions = async_sessionmaker(bind=engine, class_=AsyncSession)
    while True:
        try:
            async with sessions() as db:
                stations = await stations_with_password(db)
            if write_broker_files(FILES, stations, PUBLIC_HOST):
                logger.info(f"Broker access updated: {len(stations)} station(s) may connect")
            LAST_SYNC.touch()
            await asyncio.sleep(SYNC_INTERVAL_SECONDS)
        except Exception as error:
            # The broker keeps the files it has, so stations stay connected while the database is away.
            logger.error(f"Could not update broker access, retrying: {error}")
            await asyncio.sleep(RETRY_INTERVAL_SECONDS)


if __name__ == "__main__":
    asyncio.run(main())
