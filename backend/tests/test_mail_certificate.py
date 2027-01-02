"""The password and the mails only go to a server that can show who it is."""

import smtplib
import socket
import ssl
import threading
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.core.config import get_settings
from app.services.email_delivery import send_smtp


def certificate_for(name: str, folder):
    """Signed by nobody else. Returns the file with the certificate and that with its key."""
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key()).serial_number(1)
        .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    shown, secret = folder / "shown.pem", folder / "secret.pem"
    shown.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    secret.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    return shown, secret


class MailServer(threading.Thread):
    """Just enough SMTP for one message. Remembers every line that it was sent."""

    def __init__(self, shown, secret, offers_tls=True):
        super().__init__(daemon=True)
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(shown, secret)
        self.offers_tls = offers_tls
        self.heard: list[str] = []
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]

    def run(self):
        connection, _ = self.listener.accept()
        connection.settimeout(10)
        try:
            self.talk(connection)
        except OSError:
            pass  # The other side did not like the certificate.
        finally:
            connection.close()
            self.listener.close()

    def talk(self, connection):
        connection.sendall(b"220 test\r\n")
        lines, in_message, is_safe = connection.makefile("rb"), False, False
        while line := lines.readline():
            text = line.decode().rstrip()
            self.heard.append(text)
            word = text.split(" ")[0].upper()
            if in_message:
                in_message = text != "."
                answer = None if in_message else "250 taken"
            elif word == "EHLO":
                answer = "250-test\r\n250 AUTH PLAIN" if is_safe else f"250-test\r\n250 {'STARTTLS' if self.offers_tls else 'HELP'}"
            elif word == "STARTTLS":
                connection.sendall(b"220 go\r\n")
                connection = self.context.wrap_socket(connection, server_side=True)
                lines, is_safe, answer = connection.makefile("rb"), True, None
            else:
                in_message = word == "DATA"
                answer = {"AUTH": "235 welcome", "DATA": "354 go on", "QUIT": "221 bye"}.get(word, "250 fine")
            if answer:
                connection.sendall(answer.encode() + b"\r\n")


def send(server: MailServer) -> None:
    server.start()
    try:
        send_smtp("owner@example.com", "Hello", "secret text", get_settings().model_copy(update={
            "smtp_host": "localhost", "smtp_port": server.port, "smtp_username": "sender", "smtp_password": "not-a-real-one",
            "smtp_from_email": "noreply@example.com", "smtp_starttls": True,
        }))
    finally:
        server.join(timeout=15)


def test_a_known_certificate(tmp_path, monkeypatch):
    shown, secret = certificate_for("localhost", tmp_path)
    monkeypatch.setenv("SSL_CERT_FILE", str(shown))
    server = MailServer(shown, secret)
    send(server)
    assert any(line.startswith("AUTH PLAIN") for line in server.heard) and "secret text" in server.heard
    assert "From: DuriSense <noreply@example.com>" in server.heard
    assert any(line.startswith("Message-ID: <") and line.endswith("@example.com>") for line in server.heard)


@pytest.mark.parametrize(("name", "is_known", "reason"), [
    ("localhost", False, "self-signed certificate"), ("mail.example.com", True, "Hostname mismatch"),
])
def test_somebody_else_gets_nothing(tmp_path, monkeypatch, name, is_known, reason):
    shown, secret = certificate_for(name, tmp_path)
    if is_known:
        monkeypatch.setenv("SSL_CERT_FILE", str(shown))
    server = MailServer(shown, secret)
    with pytest.raises(ssl.SSLCertVerificationError, match=reason):
        send(server)
    assert [line.split(" ")[0].upper() for line in server.heard] == ["EHLO", "STARTTLS"]


def test_without_encryption_nothing_is_sent(tmp_path):
    """Somebody in between can hide that the server offers it."""
    server = MailServer(*certificate_for("localhost", tmp_path), offers_tls=False)
    with pytest.raises(smtplib.SMTPNotSupportedError):
        send(server)
    assert not any(line.startswith(("AUTH", "MAIL")) for line in server.heard)
