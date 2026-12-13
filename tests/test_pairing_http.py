"""Exercise the paired phone API over verified HTTPS, including a server restart."""

import json
import ssl
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPSConnection
from http.cookies import SimpleCookie
from threading import Thread
from time import monotonic, sleep
from unittest.mock import Mock
from urllib.parse import quote

import pytest
from test_roundtrip import request, web

from inkproof import engine
from inkproof.server import ReviewServer
from inkproof.store import Workspace
from inkproof.tls import local_certificate

HOST = "127.0.0.1"
SECRET = "只在测试原稿中出现的文字"
DECISION = {"version": 1, "action": "decide", "id": "R1", "decision": "agree"}


@pytest.fixture
def desk(tmp_path):
    data = (SECRET + "。").encode()
    review = {
        "id": "R1",
        "block": "L1",
        "before": SECRET,
        "title": "措辞",
        "reason": "可以更简洁",
        "suggestion": "删除赘词",
    }
    workspace = Workspace(tmp_path / "评审")
    workspace.init(engine.create("原稿.md", data, [review]), data)
    return workspace


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    cert, key, ca = local_certificate(tmp_path_factory.mktemp("pairing-ca"), HOST)
    return (cert, key), ssl.create_default_context(cafile=str(ca))


@contextmanager
def https(desk, certificates, runner=None):
    tls, context = certificates
    with ReviewServer(desk, HOST, 0, tls=tls, codex=runner is not None, runner=runner) as server:
        origin = f"https://{HOST}:{server.server_port}"
        assert server.link() == origin + "/"
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()

        def send(path, payload=None, *, cookie="", headers=None):
            client = HTTPSConnection(HOST, server.server_port, timeout=5, context=context)
            body = None if payload is None else json.dumps(payload).encode()
            fields = {"Content-Type": "application/json", "Origin": origin} if body else {}
            if cookie:
                fields["Cookie"] = cookie
            fields.update(headers or {})
            fields = {k: v for k, v in fields.items() if v is not None}
            try:
                client.request("GET" if body is None else "POST", path, body, fields)
                response = client.getresponse()
                raw = response.read()
                assert response.getheader("Cache-Control") == "no-store"
                assert response.getheader("Referrer-Policy") == "no-referrer"
                result = (
                    json.loads(raw) if response.headers.get_content_type() == "application/json" else raw
                )
                return response.status, result, response.headers
            finally:
                client.close()

        try:
            yield server, send
        finally:
            server.shutdown()
            thread.join(5)


def pair(send, code, label="我的手机"):
    status, body, headers = send("/api/pair", {"code": code, "label": label})
    assert status == 200 and body == {"ok": True}
    cookie = SimpleCookie(headers["Set-Cookie"])
    (session,) = cookie.values()
    assert session.key.startswith("__Host-") and session.value
    assert session["path"] == "/" and not session["domain"]
    assert session["secure"] and session["httponly"]
    assert session["samesite"].lower() == "lax"
    assert int(session["max-age"]) == 90 * 24 * 60 * 60
    return f"{session.key}={session.value}"


def test_prefetch_is_harmless_and_pairing_survives_restart(desk, certificates, capsys):
    with https(desk, certificates) as (server, send):
        code = server.pairing.issue()
        for _ in range(2):
            status, html, headers = send("/pair/" + quote(code, safe=""))
            assert status == 200 and not headers.get("Set-Cookie")
            assert code.encode() not in html and SECRET.encode() not in html
        assert not server.pairing.devices()
        assert send("/api/session")[:2] == (200, {"pairing": True, "authenticated": False})
        phone = pair(send, code)
        replay = send("/api/pair", {"code": code, "label": "重复配对"})
        assert replay[0] == 401 and not replay[2].get("Set-Cookie")
        (device,) = server.pairing.devices()
        assert device["label"] == "我的手机"
        tablet = pair(send, server.pairing.issue(), "平板")
        assert tablet != phone
        assert send("/api/session", cookie=phone)[:2] == (200, {"pairing": True, "authenticated": True})
        assert send("/api/action", DECISION, cookie=phone)[0] == 200
    with https(Workspace(desk.root), certificates) as (server, send):
        status, view, _ = send("/api/state", cookie=phone)
        assert status == 200 and view["items"][0]["decision"] == "agree"
        assert SECRET in view["items"][0]["before"]
        server.pairing.revoke(device["id"])
        assert not send("/api/session", cookie=phone)[1]["authenticated"]
        assert send("/api/state", cookie=phone)[0] == 401
        assert send("/api/state", cookie=tablet)[0] == 200
    out, err = capsys.readouterr()
    public_text = json.dumps([device, view, replay[1]]) + out + err
    assert code not in public_text and phone.split("=", 1)[1] not in public_text
    assert SECRET not in out + err


def test_old_http_tokens_and_unauthenticated_requests_cannot_read_drafts(desk, certificates):
    with web(desk) as plain:
        assert request(plain, "session", token="")[1]["pairing"] is False
        assert request(plain)[0] == 200
        old_token = plain.token
    with https(desk, certificates) as (server, send):
        for path in ("/api/state", "/api/report", "/api/export?version=1", "/api/codex"):
            status, result, _ = send(path)
            assert status == 401 and SECRET not in json.dumps(result, ensure_ascii=False)
        assert server.token is None
        assert send("/api/state", headers={"Authorization": "Bearer " + old_token})[0] == 401
        assert send("/api/action", DECISION)[0] == 401
        assert send("/api/pair", {"code": "invalid", "label": "手机"})[0] == 401
        assert not server.pairing.devices()


def test_two_rounds_on_same_host_can_share_a_browser(desk, certificates, tmp_path):
    other = Workspace(tmp_path / "下一轮")
    other.init(engine.create("第二稿.md", b"private draft", []), b"private draft")
    with https(desk, certificates) as (first, a), https(other, certificates) as (second, b):
        one = pair(a, first.pairing.issue())
        two = pair(b, second.pairing.issue())
        assert one.split("=", 1)[0] != two.split("=", 1)[0]
        assert b("/api/state", cookie=one)[0] == 401
        assert a("/api/state", cookie=two)[0] == 401
        # A browser sends both host-only cookies regardless of the listening port.
        both = f"{one}; {two}"
        assert a("/api/state", cookie=both)[1]["name"] == "原稿.md"
        assert b("/api/state", cookie=both)[1]["name"] == "第二稿.md"
        first.pairing.revoke("all")
        assert a("/api/state", cookie=both)[0] == 401
        assert b("/api/state", cookie=both)[0] == 200


def test_pair_and_write_require_same_origin_and_json(desk, certificates):
    run = Mock()
    with https(desk, certificates, run) as (server, send):
        invite = {"code": server.pairing.issue(), "label": "手机"}
        invalid = [
            ({"Origin": None}, 403),
            ({"Origin": "https://example.invalid"}, 403),
            ({"Origin": f"http://{HOST}:{server.server_port}"}, 403),
            ({"Origin": f"https://{HOST}:443"}, 403),
            ({"Content-Type": "text/plain"}, 415),
        ]
        for fields, expected in invalid:
            assert send("/api/pair", invite, headers=fields)[0] == expected
        cookie = pair(send, invite["code"])
        assert send("/api/action", DECISION, cookie=cookie)[0] == 200
        calls = [
            ("/api/action", DECISION | {"decision": "reject", "version": 2}),
            ("/api/codex", {"kind": "revise", "version": 2}),
        ]
        for path, payload in calls:
            for fields, expected in invalid:
                assert send(path, payload, cookie=cookie, headers=fields)[0] == expected
        assert send("/api/state", cookie=cookie)[1]["version"] == 2
        run.assert_not_called()


def test_paired_phone_runs_codex_and_signs_off_before_downloading(desk, certificates):
    proposal = {"id": "R1", "after": "样稿正文", "comment": "更简洁"}
    run = Mock(return_value={"changes": [proposal], "skipped": []})
    with https(desk, certificates, run) as (server, send):
        phone = pair(send, server.pairing.issue())
        assert send("/api/action", DECISION, cookie=phone)[0] == 200
        job = {"kind": "revise", "version": 2}
        assert send("/api/codex", job, cookie=phone)[0] == 202
        end = monotonic() + 5
        while True:
            status = send("/api/codex", cookie=phone)[1]
            if status["status"] != "running":
                break
            assert monotonic() < end, "Codex task did not finish"
            sleep(0.02)
        assert status["status"] == "done"
        run.assert_called_once()
        view = send("/api/state", cookie=phone)[1]
        assert view["items"][0]["draft"]["after"] == proposal["after"]
        assert send("/api/export?version=3", cookie=phone)[0] == 400
        accept = {"version": 3, "action": "verify", "id": "R1", "verdict": "accept"}
        assert send("/api/action", accept, cookie=phone)[0] == 200
        assert send("/api/export?version=4", cookie=phone)[:2] == (200, "样稿正文。".encode())


def test_single_use_invitation_under_concurrent_pairing(desk, certificates):
    with https(desk, certificates) as (server, send):
        code = server.pairing.issue()

        def claim(label):
            return send("/api/pair", {"code": code, "label": label})[0]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(claim, ["手机", "平板"])) == [200, 401]
        assert len(server.pairing.devices()) == 1
