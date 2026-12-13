"""Local TLS for an explicit LAN IPv4 address. Never modify the OS trust store."""

from __future__ import annotations

import os
import ssl
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from .pairing import access_folder


def _write(path, data):
    with os.fdopen(os.open(path, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600), "wb") as file:
        file.write(data)


def fingerprint(ca: Path) -> str:
    return sha256(ssl.PEM_cert_to_DER_cert(ca.read_text("ascii"))).hexdigest().upper()


def _verify_existing(cert, key, ca, ip):
    try:
        leaf, issuer = (x509.load_pem_x509_certificate(p.read_bytes()) for p in (cert, ca))
        leaf.verify_directly_issued_by(issuer)
        issuer.verify_directly_issued_by(issuer)
        current = datetime.now(timezone.utc)
        private = serialization.load_pem_private_key(key.read_bytes(), password=None)
        sans = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        limits = issuer.extensions.get_extension_for_class(x509.NameConstraints).value
        if (
            any(not c.not_valid_before_utc <= current < c.not_valid_after_utc for c in (leaf, issuer))
            or list(sans) != [x509.IPAddress(ip)]
            or limits.permitted_subtrees != [x509.IPAddress(IPv4Network(f"{ip}/32"))]
            or issuer.extensions.get_extension_for_class(x509.BasicConstraints).value.path_length != 0
            or not isinstance(private, ec.EllipticCurvePrivateKey)
            or private.public_key() != leaf.public_key()
            or issuer.public_key() == leaf.public_key()
        ):
            raise ValueError
    except (ValueError, TypeError, InvalidSignature, x509.ExtensionNotFound, UnsupportedAlgorithm):
        raise ValueError("本地证书不匹配或已过期，请恢复有效证书或指定新的 --cert 和 --key") from None


def local_certificate(root: Path, host: str) -> tuple[Path, Path, Path]:
    """Sign just one leaf, keeping the issuer's private key entirely in memory."""
    ip = IPv4Address(host)
    if not (
        ip.is_loopback
        or any(
            ip in IPv4Network(net)
            for net in (
                "10.0.0.0/8",
                "172.16.0.0/12",
                "192.168.0.0/16",
            )
        )
    ):
        raise ValueError("请指定本机局域网 IPv4 地址，或使用自己的证书")
    folder = access_folder(root) / str(ip)
    if folder.is_symlink():
        raise ValueError("证书目录不能是符号链接")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    cert, key, ca = (folder / filename for filename in ("server.pem", "server.key", "InkProof-CA.crt"))
    if any(path.exists() for path in (cert, key, ca)):
        if not all(path.is_file() and not path.is_symlink() for path in (cert, key, ca)):
            raise ValueError("本地证书不完整，请恢复工作区的证书或指定自己的证书和私钥")
        _verify_existing(cert, key, ca, ip)
        return cert, key, ca

    now = datetime.now(timezone.utc)
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"InkProof Local {ip}")])
    issuer_key = ec.generate_private_key(ec.SECP256R1())
    server_key = ec.generate_private_key(ec.SECP256R1())

    def build(subject, private, is_ca):
        public = private.public_key()
        return (
            x509.CertificateBuilder()
            .issuer_name(issuer)
            .subject_name(subject)
            .public_key(public)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=10))
            .not_valid_after(now + timedelta(days=365 if is_ca else 360))
            .add_extension(x509.BasicConstraints(ca=is_ca, path_length=0 if is_ca else None), True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public), False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), False
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=not is_ca,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=is_ca,
                    crl_sign=is_ca,
                    encipher_only=False,
                    decipher_only=False,
                ),
                True,
            )
        )

    authority = (
        build(issuer, issuer_key, True)
        .add_extension(x509.NameConstraints([x509.IPAddress(IPv4Network(f"{ip}/32"))], None), True)
        .sign(issuer_key, hashes.SHA256())
    )
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, str(ip))])
    leaf = (
        build(subject, server_key, False)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip)]), False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .sign(issuer_key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    _write(
        key,
        server_key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
    )
    _write(cert, leaf.public_bytes(pem))
    _write(ca, authority.public_bytes(pem))
    return cert, key, ca
