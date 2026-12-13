"""Independent workspaces only. No network or real device data."""

import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest

from inkproof import pairing
from inkproof.pairing import INVITE_SECONDS, SESSION_SECONDS, Pairing


@pytest.fixture
def clock(monkeypatch):
    # Keep the fake wall clock confined to the pairing module.
    class Clock:
        now = 1_800_000_000

        @classmethod
        def time(cls):
            return cls.now

    monkeypatch.setattr(pairing, "time", Clock)
    return Clock


def test_pairing_survives_restart_and_is_workspace_specific(tmp_path, clock):
    folder = tmp_path / "论文 #1"
    first = Pairing(folder)
    a, b = first.issue(), first.issue()
    assert a != b and re.fullmatch(r"[A-Za-z0-9_-]{43}", a)
    assert not first.valid(a)
    restarted = Pairing(folder)
    secret = restarted.redeem(a, "手机")
    assert secret and secret not in (a, b)
    assert first.valid(secret)
    assert restarted.redeem(a, "第二次") is None
    assert restarted.redeem(secret, "误用") is None
    assert first.redeem(b, "平板")
    assert [d["label"] for d in Pairing(folder).devices()] == ["手机", "平板"]
    assert not Pairing(tmp_path / "独立工作区").valid(secret)


def test_invite_and_session_expire_at_exact_boundary_without_renewal(tmp_path, clock):
    assert INVITE_SECONDS == 3600
    assert SESSION_SECONDS == 90 * 24 * 3600
    db = Pairing(tmp_path)
    expired, live = db.issue(), db.issue()
    clock.now += INVITE_SECONDS - 1
    secret = db.redeem(live, "设备")
    assert secret
    (device,) = db.devices()
    assert re.fullmatch("[0-9a-f]{12}", device["id"])
    assert device == {
        "id": device["id"],
        "label": "设备",
        "created": clock.now,
        "expires": clock.now + SESSION_SECONDS,
    }
    clock.now += 1
    assert db.redeem(expired, "迟到") is None
    clock.now = device["expires"] - 1
    assert db.valid(secret)
    assert db.devices() == [device]
    clock.now += 1
    assert not db.valid(secret)
    assert db.devices() == []
    assert not Pairing(tmp_path).valid(secret)


def test_simultaneous_redemption_has_one_winner(tmp_path):
    clients = [Pairing(tmp_path) for _ in range(4)]
    code = clients[0].issue()
    start = Barrier(12, timeout=10)

    def redeem(i):
        start.wait()
        return clients[i % len(clients)].redeem(code, f"设备{i}")

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(redeem, range(12)))
    assert results.count(None) == 11
    winner = next(secret for secret in results if secret)
    assert clients[0].valid(winner)
    assert len(clients[0].devices()) == 1


def test_revoke_from_second_connection_and_clear_unredeemed_codes(tmp_path):
    server, cli = Pairing(tmp_path), Pairing(tmp_path)
    a = server.redeem(server.issue(), "同名")
    b = server.redeem(server.issue(), "同名")
    code = server.issue()
    device_id = cli.devices()[0]["id"]
    assert cli.revoke(device_id)
    assert not cli.revoke(device_id)
    assert not server.valid(a)
    assert server.valid(b)
    assert cli.revoke("all")
    assert not server.valid(b)
    assert not server.devices()
    assert server.redeem(code, "受撤销") is None
    assert not cli.revoke("all")
    new_code = server.issue()
    assert cli.revoke("all")
    assert server.redeem(new_code, "也受撤销") is None
    assert server.redeem(server.issue(), "重新配对")


def test_insert_failure_does_not_burn_the_code(tmp_path, monkeypatch):
    db = Pairing(tmp_path)
    first = db.redeem(db.issue(), "第一台")
    code = db.issue()
    device_id = db.devices()[0]["id"]
    with monkeypatch.context() as patch:
        patch.setattr(pairing.secrets, "token_hex", lambda n: device_id)
        with pytest.raises(sqlite3.IntegrityError):
            db.redeem(code, "冲突")
    assert db.valid(first)
    assert db.redeem(code, "重试")
    assert len(db.devices()) == 2


def test_no_plaintext_secrets_or_client_fingerprints(tmp_path):
    db = Pairing(tmp_path)
    code = db.issue()
    assert code.encode() not in db.file.read_bytes()
    secret = db.redeem(code, "电脑")
    assert db.valid(secret)
    raw = db.file.read_bytes()
    assert secret.encode() not in raw
    assert code.encode() not in raw
    with closing(sqlite3.connect(db.file)) as conn:
        assert [row[1] for row in conn.execute("PRAGMA table_info(devices)")] == [
            "id",
            "digest",
            "label",
            "created",
            "expires",
        ]
        assert conn.execute("SELECT length(digest) FROM devices").fetchone() == (32,)


def test_label_is_short_printable_and_optional(tmp_path):
    db = Pairing(tmp_path)
    for label in (" \n\t", "手机\n\x1b\u202e 01", "长" * 100):
        assert db.redeem(db.issue(), label)
    assert [d["label"] for d in db.devices()] == ["已配对设备", "手机 01", "长" * 32]


@pytest.mark.parametrize(
    "bad", [None, "", [], 123, "a" * 44, "a" * 42, "a" * 43, "是" * 43, "' OR 1=1 --"]
)
def test_invalid_credentials_fail_closed_without_affecting_other_devices(tmp_path, bad):
    db = Pairing(tmp_path)
    secret = db.redeem(db.issue(), "真实")
    assert not db.valid(bad)
    assert db.redeem(bad, "无效") is None
    assert not db.revoke(bad)
    assert db.valid(secret)
