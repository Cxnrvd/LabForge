"""A certificate authority that lives on this computer, for lab services.

The CA and every certificate it signs stay in the config folder. Nothing is sent anywhere. The CA is
only trusted by machines and computers where someone installs it.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

CA_NAME = "LabForge Lab Root CA"
CA_YEARS = 5
SOON_DAYS = 30
_DOMAIN_RE = re.compile(r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")


class CertError(ValueError):
    """The request cannot be turned into a certificate."""


def _dir() -> Path:
    from labforge_core.services.workspace import config_dir

    return config_dir() / "ca"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o600)


def _key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def ca_exists() -> bool:
    return (_dir() / "ca.pem").is_file() and (_dir() / "ca.key").is_file()


def ensure_ca() -> x509.Certificate:
    d = _dir()
    if ca_exists():
        return x509.load_pem_x509_certificate((d / "ca.pem").read_bytes())
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, CA_NAME)])
    now = _now()
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=365 * CA_YEARS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False,
                                     key_encipherment=False, data_encipherment=False, key_agreement=False,
                                     encipher_only=False, decipher_only=False), critical=True)
        .sign(key, hashes.SHA256())
    )
    _write_private(d / "ca.key", _key_pem(key))
    (d / "ca.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert


def fingerprint(cert: x509.Certificate) -> str:
    return ":".join(f"{b:02X}" for b in cert.fingerprint(hashes.SHA256()))


def ca_info() -> dict[str, Any] | None:
    if not ca_exists():
        return None
    cert = x509.load_pem_x509_certificate((_dir() / "ca.pem").read_bytes())
    return {"name": CA_NAME, "expires": cert.not_valid_after_utc.date().isoformat(), "sha256": fingerprint(cert)}


def ca_pem() -> bytes | None:
    return (_dir() / "ca.pem").read_bytes() if ca_exists() else None


def _status(expires: dt.datetime) -> str:
    left = expires - _now()
    return "expired" if left.total_seconds() <= 0 else "expires_soon" if left.days < SOON_DAYS else "valid"


def issue(domain: str, machine: str | None = None, days: int = 365) -> dict[str, Any]:
    """Issue (or re-issue) a certificate for a domain name. The old one is replaced."""
    domain = domain.strip().lower().rstrip(".")
    if not _DOMAIN_RE.match(domain) or len(domain) > 253:
        raise CertError(f"{domain!r} is not a domain name this can make a certificate for.")
    if not 1 <= days <= 825:
        raise CertError("A certificate can last 1 to 825 days.")
    ca = ensure_ca()
    ca_key = serialization.load_pem_private_key((_dir() / "ca.key").read_bytes(), password=None)
    key = ec.generate_private_key(ec.SECP256R1())
    now = _now()
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, domain)])).issuer_name(ca.subject)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(domain)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(ca_key, hashes.SHA256())  # type: ignore[arg-type]
    )
    d = _dir() / "issued" / domain
    d.mkdir(parents=True, exist_ok=True)
    (d / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    _write_private(d / "key.pem", _key_pem(key))
    (d / "machine").write_text(machine or "", encoding="utf-8")
    return _row(domain)


def _row(domain: str) -> dict[str, Any]:
    d = _dir() / "issued" / domain
    cert = x509.load_pem_x509_certificate((d / "cert.pem").read_bytes())
    machine = (d / "machine").read_text(encoding="utf-8").strip() if (d / "machine").is_file() else ""
    return {"domain": domain, "machine": machine or None, "expires": cert.not_valid_after_utc.date().isoformat(), "status": _status(cert.not_valid_after_utc)}


def issued() -> list[dict[str, Any]]:
    base = _dir() / "issued"
    if not base.is_dir():
        return []
    return [_row(p.name) for p in sorted(base.iterdir()) if (p / "cert.pem").is_file()]
