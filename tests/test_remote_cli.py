"""Run the private handoff and recovery paths without enrolling a real machine."""

import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace

import pytest

from inkproof import cli, relay, remote
from inkproof.pairing import ACCESS_DIR
from inkproof.store import Workspace

HOST = "inkproof-1234567890.remote-test.ts.net"
HOME = "https://" + HOST


@pytest.fixture
def desk(tmp_path):
    work = Workspace(tmp_path / "示例")
    work.init(relay.create("虚构示例"), None)
    return work


def test_explicit_flags_only(desk, monkeypatch):
    args = ["-w", str(desk.root)]
    monkeypatch.setattr(remote, "_helper", lambda: pytest.fail("must reject before launching"))
    for option in ("--pair", "--codex", "--cert file", "--key key", "--port 0"):
        assert cli.main([*args, "serve", "--remote", *option.split()]) == 1
    assert cli.main([*args, "serve", "--remote-page"]) == 1
    assert cli.main([*args, "pair", "--remote"]) == 1
    for option in ("--lan", "--host 127.0.0.1"):
        with pytest.raises(SystemExit):
            cli.parser().parse_args(["serve", "--remote", *option.split()])


def test_login_page_is_local_and_escapes_link(desk, capsys):
    folder, alias = remote._channel(desk)
    assert re.fullmatch("inkproof-[0-9a-f]{10}", alias)
    assert alias == remote._channel(Workspace(desk.root))[1]
    output = f"login https://login.tailscale.com/a/example?this=1&that=2\norigin {HOME}\n"
    assert remote._wait_origin(SimpleNamespace(stdout=io.StringIO(output)), folder, True) == HOME
    dashboard = (folder / "remote.html").read_text(encoding="utf-8")
    assert "this=1&amp;that=2" in dashboard
    assert "login.tailscale" not in capsys.readouterr().out
    for address in ("https://login.tailscale.com.example.invalid", "http://tailscale.com", "file:///x"):
        with pytest.raises(ValueError):
            remote._wait_origin(
                SimpleNamespace(stdout=io.StringIO("login " + address + "\n")), folder, True
            )


def test_helper_fails_closed_on_unknown_status_or_nonfunnel_domain(tmp_path):
    for status in ("origin https://example.org", "failure secret", "ready", ""):
        process = SimpleNamespace(stdout=io.StringIO(status))
        with pytest.raises(ValueError) as error:
            remote._wait_origin(process, tmp_path, False)
        assert "secret" not in str(error.value)


@pytest.mark.parametrize(("failure", "reason"), [("approval", "授权"), ("certificate", "证书")])
def test_startup_timeout_replaces_private_login_with_recovery_help(
    desk, monkeypatch, capsys, failure, reason
):
    login = "https://login.tailscale.com/a/fictional-login-secret"
    progress = "issuing\n" if failure == "certificate" else ""
    process = SimpleNamespace(stdout=io.StringIO(f"login {login}\n{progress}error {failure}\n"))
    monkeypatch.setattr(remote, "_helper", lambda: "never-executed")
    monkeypatch.setattr(remote, "_process", lambda *args: nullcontext(process))

    with pytest.raises(ValueError, match=reason) as error:
        remote.serve_remote(desk, page=True)

    dashboard = (desk.root / ACCESS_DIR / "remote.html").read_text(encoding="utf-8")
    # Exclude the permanent warning about not sharing authorization links.
    message = dashboard.split("<small>", 1)[0]
    assert reason in message
    assert re.search("重新|重试|检查|确认|稍后", message)
    assert 'http-equiv="refresh"' not in dashboard
    captured = capsys.readouterr()
    outputs = dashboard + str(error.value) + captured.out + captured.err
    for private in ("fictional-login-secret", "/pair/", "<svg"):
        assert private not in outputs


@contextmanager
def handoff(desk, monkeypatch, *, graceful=False):
    """A pipe stub announces the origin; the actual Python HTTP backend is used."""
    stop = Event()
    process = SimpleNamespace(
        stdin=io.StringIO(),
        stdout=io.StringIO(f"origin {HOME}\nready\n"),
        poll=lambda: 1 if stop.is_set() else None,
    )
    folder = desk.root / ACCESS_DIR
    dashboard = folder / "remote.html"

    @contextmanager
    def fake_helper(binary, state_folder, name):
        assert state_folder == folder
        yield process

    monkeypatch.setattr(remote, "_helper", lambda: "never-executed")
    monkeypatch.setattr(remote, "_process", fake_helper)
    with ThreadPoolExecutor() as pool:
        worker = pool.submit(remote.serve_remote, desk, page=True)
        try:
            deadline = monotonic() + 5
            while monotonic() < deadline:
                if worker.done():
                    worker.result()
                if dashboard.exists() and "<svg" in dashboard.read_text(encoding="utf-8"):
                    break
                sleep(0.02)
            else:
                pytest.fail("local QR was not generated")
            port, key = process.stdin.getvalue().strip().split()
            assert re.fullmatch("[0-9a-f]{64}", key)
            assert key not in dashboard.read_text(encoding="utf-8")

            def request(path, body=None, *, marker=key, cookie=""):
                conn = HTTPConnection("127.0.0.1", int(port), timeout=4)
                headers = {
                    "Host": HOST,
                    "Origin": HOME,
                    "Content-Type": "application/json",
                    "Cookie": cookie,
                }
                if marker is not None:
                    headers["X-InkProof-Bridge"] = marker
                try:
                    conn.request(
                        "POST" if body else "GET", path, json.dumps(body) if body else None, headers
                    )
                    response = conn.getresponse()
                    return response.status, json.loads(response.read()), response.getheader("Set-Cookie")
                finally:
                    conn.close()

            yield request, key
        finally:
            if graceful:
                worker.result(timeout=5)
            else:
                stop.set()
                with pytest.raises(ValueError, match="已停止"):
                    worker.result(timeout=5)
    assert "<svg" not in dashboard.read_text(encoding="utf-8")


def test_local_shutdown_closes_only_this_bridge(desk, monkeypatch):
    args = ["-w", str(desk.root)]
    with handoff(desk, monkeypatch, graceful=True):
        assert cli.main([*args, "stop-remote"]) == 0
        assert cli.main([*args, "pair", "--remote"]) == 1
    assert cli.main([*args, "stop-remote"]) == 1
    assert desk.read()[0]["name"] == "虚构示例"


def test_stopped_service_cannot_issue_invites_even_with_stale_origin(desk, monkeypatch, capsys):
    site = desk.root / ACCESS_DIR / "remote-origin"
    with handoff(desk, monkeypatch):
        assert site.read_text(encoding="utf-8") == HOME
    assert not site.exists()
    capsys.readouterr()
    monkeypatch.setattr(remote.Pairing, "issue", lambda self: pytest.fail("issued an offline invite"))
    args = ["-w", str(desk.root), "pair", "--remote"]
    assert cli.main(args) == 1
    # Simulate an unclean shutdown that left a previously valid site on disk.
    site.write_text(HOME, encoding="utf-8")
    assert cli.main([*args, "--qr"]) == 1
    captured = capsys.readouterr()
    assert "/pair/" not in captured.out + captured.err


def test_program_and_browser_keep_their_identity_across_restarts(desk, monkeypatch, capsys):
    with handoff(desk, monkeypatch) as (request, key):
        assert request("/api/session", marker=None)[0] == 403
        assert request("/api/session", marker="0")[0] == 403
        assert request("/api/state")[0] == 401
        assert cli.main(["-w", str(desk.root), "pair", "--remote"]) == 0
        output = capsys.readouterr().out
        assert key not in output and "10 分钟" in output
        code = output.split(HOME + "/pair/")[1].splitlines()[0]
        status, _, header = request("/api/pair", {"code": code, "label": "虚构手机"})
        assert status == 200
        session = SimpleCookie(header)
        cookie = next(iter(session.values())).OutputString().split(";")[0]
        assert request("/api/state", cookie=cookie)[1]["name"] == "虚构示例"
    with handoff(Workspace(desk.root), monkeypatch) as (request, next_key):
        assert key != next_key
        assert request("/api/state", marker=key, cookie=cookie)[0] == 403
        assert request("/api/state", cookie=cookie)[0] == 200
        assert cli.main(["-w", str(desk.root), "revoke", "all"]) == 0
        assert request("/api/state", cookie=cookie)[0] == 401
