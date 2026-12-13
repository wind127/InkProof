"""Simulate the local hop from a trusted Tailscale HTTPS proxy.

The tailnet name is only a header value. All sockets connect to 127.0.0.1.
No running service, Tailscale client, real manuscript or machine credentials.
"""

import json
from contextlib import contextmanager
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from threading import Thread
from types import SimpleNamespace

import pytest

from inkproof import pairing, relay
from inkproof.pairing import Pairing
from inkproof.server import ReviewServer
from inkproof.store import Workspace

LOOPBACK = "127.0.0.1"
HOST = "inkproof.sample-tail.ts.net"
ORIGIN = "https://" + HOST
PRIVATE = "只存在于测试中转通道中的合成评语"


@pytest.fixture
def desk(tmp_path):
    workspace = Workspace(tmp_path / "synthetic-relay")
    state = relay.send(
        relay.create("代理测试"),
        None,
        {
            "requestId": "test-batch-01",
            "items": [{"id": "R1", "title": "检查数值", "text": PRIVATE}],
        },
    )
    workspace.init(state, None)
    return workspace


@contextmanager
def remote(desk):
    with ReviewServer(desk, LOOPBACK, 0, remote_origin=ORIGIN) as server:
        assert server.server_address[0] == LOOPBACK and server.link() == ORIGIN + "/"
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()

        def send(path, payload=None, *, host=HOST, origin=ORIGIN, cookie=None, extra=()):
            conn = HTTPConnection(LOOPBACK, server.server_port, timeout=4)
            body = json.dumps(payload).encode() if payload is not None else None
            try:
                # Use the low-level API so missing and duplicated headers really
                # reach the application without HTTPConnection replacing them.
                conn.putrequest("POST" if body else "GET", path, skip_host=True)
                if host is not None:
                    conn.putheader("Host", host)
                if body:
                    if origin is not None:
                        conn.putheader("Origin", origin)
                    conn.putheader("Content-Type", "application/json")
                    conn.putheader("Content-Length", str(len(body)))
                if cookie:
                    conn.putheader("Cookie", cookie)
                for key, value in extra:
                    conn.putheader(key, value)
                conn.endheaders(body)
                response = conn.getresponse()
                raw = response.read()
                assert response.getheader("Cache-Control") == "no-store"
                assert response.getheader("Referrer-Policy") == "no-referrer"
                data = (
                    json.loads(raw) if response.headers.get_content_type() == "application/json" else raw
                )
                return response.status, data, response.headers
            finally:
                conn.close()

        try:
            yield server, send
        finally:
            server.shutdown()
            thread.join(5)


def pair(send, code):
    status, result, headers = send("/api/pair", {"code": code, "label": "测试手机"})
    assert status == 200 and result == {"ok": True}
    (session,) = SimpleCookie(headers["Set-Cookie"]).values()
    assert session.key.startswith("__Host-") and session.value
    assert session["secure"] and session["httponly"]
    assert session["samesite"].lower() in {"strict", "lax"}
    assert session["path"] == "/" and not session["domain"]
    return f"{session.key}={session.value}"


def test_remote_relay_persists_across_restart_and_honors_local_revocation(desk):
    with remote(desk) as (server, send):
        assert send("/api/session")[:2] == (200, {"pairing": True, "authenticated": False})
        for path in ("/api/state", "/api/report"):
            status, result, _ = send(path)
            assert status == 401 and PRIVATE not in str(result)
        assert send("/api/state", extra=[("Authorization", "Bearer unrelated")])[0] == 401
        code = server.pairing.issue()
        cookie = pair(send, code)
        replay = send("/api/pair", {"code": code})
        assert replay[0] == 401 and not replay[2].get("Set-Cookie")
        assert send("/api/session", cookie=cookie)[1]["authenticated"]
        status, view, _ = send("/api/state", cookie=cookie)
        assert status == 200 and view["mode"] == "relay"
        assert view["items"][0]["messages"][0]["text"] == PRIVATE
        action = {
            "action": "reply",
            "round": view["round"],
            "id": "R1",
            "kind": "comment",
            "after": 1,
            "text": "请说明依据",
            "clientId": "phone_001",
        }
        assert send("/api/action", action)[0] == 401
        assert send("/api/action", action, cookie=cookie)[0] == 200
        assert send("/api/codex", {"kind": "review", "version": 2}, cookie=cookie)[0] in (403, 404)
    with remote(Workspace(desk.root)) as (_, send):
        status, view, _ = send("/api/state", cookie=cookie)
        assert status == 200 and view["items"][0]["messages"][-1]["text"] == "请说明依据"
        cli = Pairing(desk.root)
        (device,) = cli.devices()
        assert device["label"] == "测试手机" and cli.revoke(device["id"])
        assert not send("/api/session", cookie=cookie)[1]["authenticated"]
        assert send("/api/state", cookie=cookie)[0] == 401
        assert send("/api/action", action, cookie=cookie)[0] == 401


def test_proxy_headers_cannot_replace_exact_host_or_origin(desk):
    with remote(desk) as (server, send):
        forwarded = [
            ("X-Forwarded-Host", HOST),
            ("X-Forwarded-Proto", "https"),
            ("Forwarded", f"host={HOST};proto=https"),
        ]
        for host in (None, "127.0.0.1", f"{HOST}:8080", HOST + ".invalid", "other.sample-tail.ts.net"):
            assert send("/api/session", host=host, extra=forwarded)[0] == 403
        assert send("/api/state", extra=[("Host", HOST)])[0] == 403
        code = server.pairing.issue()
        for origin in (
            None,
            "null",
            "http://" + HOST,
            ORIGIN + ".invalid",
            "https://other.sample-tail.ts.net",
        ):
            status, _, headers = send("/api/pair", {"code": code}, origin=origin, extra=forwarded)
            assert status == 403 and not headers.get("Set-Cookie")
        assert send("/api/pair", {"code": code}, extra=[("Origin", ORIGIN)])[0] == 403
        cookie = pair(send, code)
        assert send("/api/state", cookie=cookie, host=LOOPBACK, extra=forwarded)[0] == 403
        action = {
            "action": "reply",
            "round": desk.read()[0]["round"],
            "id": "R1",
            "kind": "agree",
            "text": "",
            "after": 1,
            "clientId": "phone_002",
        }
        for origin in (None, "https://other.sample-tail.ts.net"):
            assert send("/api/action", action, origin=origin, cookie=cookie, extra=forwarded)[0] == 403
        assert desk.read()[0]["version"] == 1


def test_remote_invite_lasts_exactly_ten_minutes(desk, monkeypatch):
    now = 1_800_000_000
    monkeypatch.setattr(pairing, "time", SimpleNamespace(time=lambda: now))
    with remote(desk) as (server, send):
        first, second = server.pairing.issue(), server.pairing.issue()
        local = Pairing(desk.root)
        local_code = local.issue()
        now += 599
        cookie = pair(send, first)
        now += 1
        assert send("/api/pair", {"code": second})[0] == 401
        assert send("/api/state", cookie=cookie)[0] == 200
        assert local.redeem(local_code, "本地设备")


def test_lan_and_remote_secrets_are_separate_even_if_cookie_name_is_replaced(desk):
    cli = Pairing(desk.root)
    local_code = cli.issue()
    with remote(desk) as (server, send):
        remote_code = server.pairing.issue()
        assert send("/api/pair", {"code": local_code})[0] == 401
        assert cli.redeem(remote_code, "本地设备") is None
        local_secret = cli.redeem(local_code, "本地设备")
        assert local_secret and cli.valid(local_secret)
        cookie = pair(send, remote_code)
        name, secret = cookie.split("=", 1)
        assert not cli.valid(secret) and not server.pairing.valid(local_secret)
        assert send("/api/state", cookie=f"{name}={local_secret}")[0] == 401
        assert len(cli.devices()) == 2
        pending = server.pairing.issue()
        assert cli.revoke("all")
        assert send("/api/state", cookie=cookie)[0] == 401
        assert send("/api/pair", {"code": pending})[0] == 401
        assert not cli.valid(local_secret)


@pytest.mark.parametrize(
    "options",
    [
        {"host": "0.0.0.0"},
        {"host": "192.168.0.5"},
        {"codex": True},
        {"tls": ("unused.pem", "unused.key")},
        {"remote_origin": "http://" + HOST},
        {"remote_origin": "https://example.invalid"},
        {"remote_origin": "https://notts.net"},
        {"remote_origin": ORIGIN + ".invalid"},
        {"remote_origin": ORIGIN + "/prefix"},
        {"remote_origin": "https://user@" + HOST},
        {"remote_origin": ORIGIN + "?other=true"},
    ],
)
def test_invalid_remote_config_is_rejected_before_binding(desk, monkeypatch, options):
    def forbid_bind(self):
        pytest.fail("unsafe configuration reached socket.bind")

    monkeypatch.setattr(ReviewServer, "server_bind", forbid_bind)
    config = {"host": LOOPBACK, "port": 0, "remote_origin": ORIGIN} | options
    with pytest.raises(ValueError):
        ReviewServer(desk, **config)


def test_remote_mode_rejects_legacy_document_workspaces(tmp_path, monkeypatch):
    from inkproof import engine

    data = "仅用于模拟普通论文工作区".encode()
    workspace = Workspace(tmp_path / "test-doc")
    workspace.init(engine.create("样稿.md", data, []), data)
    monkeypatch.setattr(ReviewServer, "server_bind", lambda self: pytest.fail("not a relay"))
    with pytest.raises(ValueError):
        ReviewServer(workspace, LOOPBACK, 0, remote_origin=ORIGIN)
