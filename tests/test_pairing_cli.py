"""The invitation and revocation console stays on the computer."""

import hashlib
import ssl
from pathlib import Path

import pytest
from cryptography import x509

from inkproof.cli import main
from inkproof.demo import demo
from inkproof.pairing import ACCESS_DIR, Pairing
from inkproof.server import ReviewServer
from inkproof.store import Workspace
from inkproof.tls import fingerprint, local_certificate


def test_issuer_does_not_persist_and_restarts_keep_identity(tmp_path):
    host = "192.168.0.12"
    cert, key, ca = local_certificate(tmp_path, host)
    first = [p.read_bytes() for p in (cert, key, ca)]
    assert set(key.parent.iterdir()) == {cert, key, ca}
    leaf, issuer = (x509.load_pem_x509_certificate(p.read_bytes()) for p in (cert, ca))
    assert issuer.extensions.get_extension_for_class(x509.BasicConstraints).value.path_length == 0
    assert not leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    assert issuer.public_key().public_numbers() != leaf.public_key().public_numbers()
    san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert [str(ip) for ip in san.get_values_for_type(x509.IPAddress)] == [host]
    raw = ssl.PEM_cert_to_DER_cert(ca.read_text("ascii"))
    assert fingerprint(ca) == hashlib.sha256(raw).hexdigest().upper()
    assert [p.read_bytes() for p in local_certificate(tmp_path, host)] == first
    key.rename(key.with_suffix(".bak"))
    with pytest.raises(ValueError, match="不完整"):
        local_certificate(tmp_path, host)
    assert ca.read_bytes() == first[-1]


@pytest.mark.parametrize("host", ["0.0.0.0", "8.8.8.8", "../outside", "localhost"])
def test_local_certs_only_for_loopback_or_lan(tmp_path, host):
    with pytest.raises(ValueError):
        local_certificate(tmp_path, host)
    assert not list(tmp_path.iterdir())


def test_cli_pair_list_revoke(tmp_path, monkeypatch, capsys):
    desk = Workspace(tmp_path / "测试")
    desk.init(*demo())
    args = ["-w", str(desk.root)]
    host = "127.0.0.1"
    invite = [*args, "pair", "--host", host, "--port", "9876"]
    assert main(invite) == 1
    assert main([*args, "serve", "--cert", "none"]) == 1
    assert not (desk.root / ACCESS_DIR / "pairing.sqlite3").exists()
    monkeypatch.setattr(ReviewServer, "serve_forever", lambda self: None)
    assert main([*args, "serve", "--pair", "--port", "0"]) == 0
    output = capsys.readouterr().out
    assert "SHA-256" in output and "https://127.0.0.1:" in output
    assert "/pair/" not in output and "token=" not in output
    pairing = Pairing(desk.root)
    assert main(invite) == 0
    line = capsys.readouterr().out.splitlines()[-1]
    assert line.startswith("https://127.0.0.1:9876/pair/")
    secret = pairing.redeem(line.split("/")[-1], "我的手机")
    assert pairing.valid(secret)
    (device,) = pairing.devices()
    assert main([*args, "devices"]) == 0
    text = capsys.readouterr().out
    assert device["id"] in text and device["label"] in text and secret not in text
    assert main([*args, "revoke", device["id"]]) == 0
    assert not pairing.valid(secret)
    pending = pairing.issue()
    assert main([*args, "revoke", "all"]) == 0
    assert pairing.redeem(pending, "手机") is None
    assert main([*args, "revoke", "missing"]) == 1
    cert, key, _ = local_certificate(Path(desk.root), host)
    assert main([*args, "serve", "--cert", str(cert), "--key", str(key), "--port", "0"]) == 0
    assert "https://127.0.0.1:" in capsys.readouterr().out


@pytest.mark.parametrize("part", [0, 1, 2])
def test_preexisting_workspace_and_mismatched_credentials(tmp_path, part):
    ignore = tmp_path / ".gitignore"
    ignore.write_text("user-data/\n", encoding="utf-8")
    host = "192.168.0.12"
    files = local_certificate(tmp_path, host)
    assert ignore.read_text(encoding="utf-8") == "user-data/\n"
    assert (tmp_path / ACCESS_DIR / ".gitignore").read_bytes().strip() == b"*"
    assert Pairing(tmp_path).file.parent == files[0].parent.parent
    files[part].write_bytes(local_certificate(tmp_path / "other", host)[part].read_bytes())
    with pytest.raises(ValueError, match="不匹配"):
        local_certificate(tmp_path, host)
