"""Exercise desktop controls with a synthetic relay and a stub, never the real desktop."""

import json
import ssl
import sys
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPSConnection
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_remote_http import HOST, ORIGIN
from test_roundtrip import request

from inkproof import cli, relay, remote
from inkproof.demo import demo
from inkproof.errors import Conflict
from inkproof.server import ReviewServer
from inkproof.store import Workspace
from inkproof.tls import local_certificate


@pytest.fixture
def desk(tmp_path):
    workspace = Workspace(tmp_path / "relay")
    workspace.init(relay.create("原会话测试"), None)
    return workspace


@contextmanager
def web(desk, **options):
    with ReviewServer(desk, port=0, **options) as server:
        worker = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join(5)


def post(client, raw, **headers):
    try:
        client.request("POST", "/api/desktop", raw, {"Content-Type": "application/json"} | headers)
        response = client.getresponse()
        response.read()
        return response.status
    finally:
        client.close()


def test_disabled_and_enabled_on_loopback(desk):
    before = desk.read()
    packet = {"round": before[0]["round"], "action": "inspect"}
    with web(desk) as server:
        assert "desktopControls" not in request(server)[1]
        assert request(server, "desktop", packet)[0] == 404
    desktop = Mock()
    desktop.handle.return_value = {"model": "test-model", "level": 1}
    with web(desk, desktop=desktop) as server:
        assert request(server, "desktop", packet, token="invalid")[0] == 401
        assert "desktopControls" not in request(server, "session")[1]
        assert request(server)[1]["desktopControls"] is True
        assert request(server, "desktop")[0] == 404
        assert request(server, "action", packet)[0] == 400
        assert request(server, "desktop", packet | {"round": "other"})[0] == 409
        assert request(server, "desktop", {"action": "inspect"})[0] == 400
        assert request(server, "desktop", [packet])[0] == 400
        assert request(server, "desktop?window=123", packet)[0] == 400
        headers = {"Authorization": "Bearer " + server.token}
        raw = json.dumps(packet)
        assert (
            post(
                HTTPConnection(*server.server_address), raw, **headers, **{"Content-Type": "text/plain"}
            )
            == 415
        )
        for key in ("action", "round"):
            duplicate = '{"' + key + '":"discarded",' + raw[1:]
            assert post(HTTPConnection(*server.server_address), duplicate, **headers) == 400
        desktop.handle.assert_not_called()
        assert request(server, "desktop", packet) == (200, desktop.handle.return_value)
        desktop.handle.assert_called_once_with({"action": "inspect"})
        desktop.handle.side_effect = Conflict("设置已改变")
        payload = {"action": "effort", "level": 2, "revision": "old"}
        assert request(server, "desktop", packet | payload) == (409, {"error": "设置已改变"})
        desktop.handle.assert_called_with(payload)
        assert not server.jobs
    assert desk.read() == before


def test_replacement_round_never_inherits_desktop_binding(desk):
    desktop = Mock()
    with web(desk, desktop=desktop) as server:
        original = request(server)[1]["round"]
        desk.update(lambda state, data, packet: state | {"round": "replacement"}, {})
        assert "desktopControls" not in request(server)[1]
        for key in (original, "replacement"):
            assert request(server, "desktop", {"round": key, "action": "inspect"})[0] == 409
        desktop.handle.assert_not_called()


@pytest.mark.parametrize("funnel", [False, True])
def test_paired_controls_require_live_cookie_origin_and_bridge(desk, funnel):
    desktop = Mock()
    desktop.handle.return_value = {"model": "test-model"}
    if funnel:
        options = {"remote_origin": ORIGIN}
    else:
        cert, key, ca = local_certificate(desk.root, "127.0.0.1")
        context = ssl.create_default_context(cafile=str(ca))
        options = {"tls": (cert, key)}
    with web(desk, desktop=desktop, **options) as server:
        raw = json.dumps({"action": "inspect", "round": desk.read()[0]["round"]})
        headers = {"Origin": server.origin}
        if funnel:
            server.bridge_key = b"test-key"
            headers.update({"Host": HOST, "X-InkProof-Bridge": "test-key"})

        def send(**changes):
            if funnel:
                client = HTTPConnection(*server.server_address)
            else:
                client = HTTPSConnection(*server.server_address, context=context)
            return post(client, raw, **(headers | changes))

        assert send() == 401
        secret = server.pairing.redeem(server.pairing.issue(), "合成手机")
        headers["Cookie"] = f"{server.cookie}={secret}"
        assert send(Origin="https://wrong.invalid") == 403
        if funnel:
            assert send(**{"X-InkProof-Bridge": "wrong"}) == 403
        desktop.handle.assert_not_called()
        assert send() == 200
        server.pairing.revoke("all")
        assert send() == 401
        desktop.handle.assert_called_once_with({"action": "inspect"})


def test_opt_in_before_binding_and_cli_transport(desk, tmp_path, monkeypatch):
    bind = Mock()
    module = SimpleNamespace(DesktopControls=SimpleNamespace(bind=bind))
    monkeypatch.setitem(sys.modules, "inkproof.desktop", module)
    seen = []
    monkeypatch.setattr(ReviewServer, "serve_forever", lambda self: seen.append(self.desktop))
    args = ["-w", str(desk.root), "serve"]
    flag = "--desktop-controls"
    assert cli.main([*args, "--port", "0"]) == 0
    assert seen == [None]
    for extra in (["--codex"], ["--lan"], ["--host", "192.168.0.5"], ["--remote", "--pair"]):
        assert cli.main([*args, flag, *extra]) == 1
    document = Workspace(tmp_path / "doc")
    document.init(*demo())
    assert cli.main(["-w", str(document.root), "serve", flag]) == 1
    with pytest.raises(ValueError, match="--desktop-controls"):
        ReviewServer(document, port=0, desktop=Mock())
    with pytest.raises(ValueError, match="HTTPS"):
        ReviewServer(desk, "0.0.0.0", 0, desktop=Mock())
    bind.assert_not_called()
    assert cli.main([*args, "--port", "0", "--pair", flag]) == 0
    assert seen == [None, bind.return_value]
    bridge = Mock(return_value=None)
    monkeypatch.setattr(remote, "serve_remote", bridge)
    assert cli.main([*args, "--remote", flag]) == 0
    assert bridge.call_args.kwargs["desktop"] is bind.return_value
    assert bridge.call_args.args[0].expected == desk.read()[0]["round"]
