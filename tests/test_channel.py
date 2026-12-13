"""Cross-process, authenticated phone ↔ agent relay on a real SQLite workspace."""

import json
import ssl
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

import pytest
from test_pairing_http import https, pair
from test_roundtrip import request

from inkproof import relay
from inkproof.cli import main
from inkproof.server import ReviewServer
from inkproof.store import Workspace
from inkproof.tls import local_certificate

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "relay.json"
NOTE = "  先回答这一点：为什么？\n保留原句和公式 α + β = γ。\n请别直接改稿。 👋  "


@contextmanager
def web(desk):
    with ReviewServer(desk, port=0) as server:
        t = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        t.start()
        try:
            yield server
        finally:
            server.shutdown()
            t.join(5)


def cli(desk, *args, data=None):
    cmd = [sys.executable, "-X", "utf8", "-m", "inkproof", "-w", str(desk.root), *args]
    result = subprocess.run(
        cmd,
        input=json.dumps(data, ensure_ascii=False),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def feedback(state, key="phone-001", ident="R1", after=1, **fields):
    return {
        "action": "reply",
        "round": state["round"],
        "id": ident,
        "clientId": key,
        "kind": "question",
        "text": NOTE,
        "after": after,
    } | fields


def batch(seq):
    return {
        "requestId": "reply-01",
        "items": [
            {
                "id": "R1",
                "kind": "answer",
                "text": "调查时间点相同，无法确定先后。",
                "replyTo": seq,
            }
        ],
    }


@pytest.fixture
def desk(tmp_path):
    root = tmp_path / "讨论区"
    assert main(["-w", str(root), "relay", "三审", "--items", str(EXAMPLE)]) == 0
    return Workspace(root)


def test_original_agent_waits_replays_and_replies_after_restart(desk, capsys):
    with web(desk) as server, ThreadPoolExecutor() as pool:
        state = request(server)[1]
        assert state["mode"] == "relay" and not server.jobs
        assert not any(k in state for k in ("prompt", "codex", "sha256", "exportName"))
        assert request(server, "state?since=1")[1]["unchanged"]
        started = pool.submit(cli, desk, "--round", state["round"], "inbox", "--wait", "5")
        packet = feedback(state)
        assert request(server, "action", packet)[0] == 200
        assert request(server, "action", packet)[0] == 200
        info = started.result(timeout=12)
        assert info["cursor"] == 3 and info["ack"] == 0
        (msg,) = info["messages"]
        assert msg["kind"] == "question" and msg["text"] == NOTE and msg["replyTo"] == 1
        assert msg["title"] == state["items"][0]["title"]
        assert request(server, "state?since=1")[1]["version"] == 2
    # Interrupt after receipt but before ack. No author message is lost.
    assert cli(desk, "inbox") == info
    assert main(["-w", str(desk.root), "--round", "other", "ack", "3"]) == 1
    assert main(["-w", str(desk.root), "ack", "2"]) == 1
    response = cli(desk, "send", "-", "--ack", "3", data=batch(3))
    assert response["ack"] == 3 and response["items"] == 2
    assert cli(desk, "send", "-", "--ack", "3", data=batch(3)) == response
    with web(Workspace(desk.root)) as server:
        current = request(server)[1]
        assert current["items"][0]["messages"][-1]["replyTo"] == 3
        assert request(server, "action", packet)[1] == current
        assert request(server, "action", feedback(state, "stale-001"))[0] == 409
        assert request(server, "action", feedback(state, "other-001", "R2", 2, kind="reject"))[0] == 200
        report = request(server, "report")[1].decode()
        assert "调查时间点相同" in report and "请别直接改稿" in report
    assert [r["seq"] for r in cli(desk, "inbox")["messages"]] == [5]
    assert [r["seq"] for r in cli(desk, "inbox", "--after", "0")["messages"]] == [3, 5]
    capsys.readouterr()
    assert main(["-w", str(desk.root), "status"]) == 0
    assert json.loads(capsys.readouterr().out)["ack"] == 3


def test_send_and_ack_are_atomic(desk, tmp_path):
    original, _ = desk.read()
    desk.update(relay.reply, feedback(original))
    before = desk.read()
    path = tmp_path / "reply.json"
    path.write_text(json.dumps(batch(3)), encoding="utf-8")
    assert main(["-w", str(desk.root), "send", str(path), "--ack", "9"]) == 1
    assert before == desk.read()
    assert desk.wait_for_feedback(3, 0)["messages"] == []
    with pytest.raises(ValueError):
        desk.wait_for_feedback(3, -1)


def test_phone_is_author_only_no_model_no_source(desk, tmp_path):
    with pytest.raises(ValueError, match="--codex"):
        ReviewServer(desk, port=0, codex=True)
    with web(desk) as server:
        assert request(server, token="wrong")[0] == 401
        state = request(server)[1]
        for path in ("send", "ack", "codex", "export", "history"):
            assert request(server, path, {})[0] == 404
        for bad in (
            batch(1),
            {"cursor": 1},
            feedback(state, kind="result"),
            feedback(state, role="agent"),
        ):
            assert request(server, "action", bad)[0] == 400
        assert request(server)[1] == state
        assert request(server, "action", feedback(state, text="学" * 8000))[0] == 200
    source = tmp_path / "untouched.md"
    for cmd in (["export", str(source)], ["propose", "-"], ["prompt"], ["context"]):
        assert main(["-w", str(desk.root), *cmd]) == 1
    assert not source.exists()
    assert main(["-w", str(desk.root), "report", str(source)]) == 0
    assert main(["-w", str(desk.root), "report", str(source)]) == 1


def test_same_thread_race_does_not_overwrite_other_feedback(desk):
    with web(desk) as server, ThreadPoolExecutor() as pool:
        state = request(server)[1]

        def post(i):
            return request(server, "action", feedback(state, f"client-{i:02}", text=str(i)))[0]

        assert sorted(pool.map(post, range(2))) == [200, 409]
        assert len(relay.inbox(desk.read()[0])["messages"]) == 1


def test_relay_pairing_wait_and_reconnect(desk, tmp_path):
    cert, key, ca = local_certificate(tmp_path / "local-ca", "127.0.0.1")
    credentials = (cert, key), ssl.create_default_context(cafile=str(ca))
    with https(desk, credentials) as (server, send):
        assert send("/api/state")[0] == 401
        cookie = pair(send, server.pairing.issue())
        state = send("/api/state", cookie=cookie)[1]
        packet = feedback(state)
        assert send("/api/action", packet, cookie=cookie, headers={"Origin": None})[0] == 403
        assert send("/api/action", packet, cookie=cookie)[0] == 200
    restarted = Workspace(desk.root)
    with https(restarted, credentials) as (_, send):
        view = send("/api/state", cookie=cookie)[1]
        assert view["items"][0]["messages"][-1]["text"] == NOTE
        assert send("/api/action", packet, cookie=cookie)[1] == view
        assert send("/api/codex", {"kind": "review", "version": 2}, cookie=cookie)[0] == 404
        assert len(restarted.wait_for_feedback(None, 0)["messages"]) == 1


def test_relay_cli_runs_without_document_or_agent_modules(tmp_path):
    code = """
import sys
from inkproof.cli import main
assert main(['-w', sys.argv[1], 'relay', 'standalone']) == 0
assert main(['-w', sys.argv[1], 'inbox']) == 0
assert all('inkproof.' + m not in sys.modules for m in ('engine', 'documents', 'runner', 'automation'))
"""
    subprocess.run(
        [sys.executable, "-S", "-c", code, str(tmp_path / "relay")],
        cwd=EXAMPLE.parents[1],
        check=True,
        timeout=10,
    )
