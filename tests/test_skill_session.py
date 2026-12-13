"""The project-bound skill client, invoked like an agent in a separate process."""

import json
import ssl
import subprocess
import sys
from http.client import HTTPSConnection
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

import pytest

from inkproof import relay, remote
from inkproof.demo import demo
from inkproof.pairing import ACCESS_DIR
from inkproof.store import Workspace
from inkproof.tls import fingerprint

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "inkproof" / "scripts" / "session.py"
REVIEW = {
    "requestId": "batch-001",
    "items": [{"id": "R1", "title": "分数差还是百分比？", "text": "从 72 分到 78 分，相差 6 分。"}],
}
NOTE = "  用分数差。\n保留 72 分和 78 分。  "


def session(project, *action, channel=None, round_id=None, packet=None, reject=False):
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPT), "--project", str(project)]
    if channel is not None:
        command.extend(["--channel", channel])
    if round_id is not None:
        command.extend(["--round", round_id])
    result = subprocess.run(
        [*command, *action],
        cwd=project.parent,
        input=json.dumps(packet, ensure_ascii=False) if packet is not None else "",
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )
    if reject:
        assert result.returncode != 0, result.stdout
        assert "Traceback" not in result.stderr, result.stderr
        return
    assert result.returncode == 0, result.stderr
    if action[0] == "open":
        assert len(result.stdout.splitlines()) == 1
    return json.loads(result.stdout)


def author(round_id, after, kind="request", text=NOTE):
    return {
        "action": "reply",
        "round": round_id,
        "id": "R1",
        "clientId": f"phone-{after:04d}",
        "kind": kind,
        "text": text,
        "after": after,
    }


def test_same_project_names_and_named_channels_are_independent(tmp_path):
    first = tmp_path / "甲" / "毕业 论文"
    second = tmp_path / "乙" / "毕业 论文"
    first.mkdir(parents=True)
    second.mkdir(parents=True)
    a = session(first, "open", "本轮评审")
    b = session(second, "open", "本轮评审")
    c = session(first, "open", "本轮评审", channel="chapter-4")
    assert len({a["round"], b["round"], c["round"]}) == 3
    for project, channel, info in [(first, None, a), (second, None, b), (first, "chapter-4", c)]:
        folder = ".inkproof-review" + (f"-{channel}" if channel else "")
        state, _ = Workspace(project / folder).read()
        assert state["mode"] == "relay"
        assert state["round"] == info["round"] and state["name"] == info["name"] == "本轮评审"
    session(first, "send", "-", channel="chapter-4", round_id=c["round"], packet=REVIEW)
    assert session(first, "status", round_id=a["round"])["items"] == []
    assert session(second, "status", round_id=b["round"])["items"] == []
    assert session(first, "open", "本轮评审", channel="chapter-4")["round"] == c["round"]
    (item,) = session(first, "status", channel="chapter-4", round_id=c["round"])["items"]
    assert item["id"] == "R1"


@pytest.mark.parametrize("channel", ["../outside", r"..\outside", "sub/../../outside"])
def test_channel_cannot_escape_the_project(tmp_path, channel):
    project = tmp_path / "论文"
    project.mkdir()
    session(project, "open", "越界", channel=channel, reject=True)
    assert list(tmp_path.iterdir()) == [project]
    assert not list(project.iterdir())


def test_missing_or_wrong_round_cannot_read_or_write(tmp_path):
    project = tmp_path / "论文"
    project.mkdir()
    desk = Workspace(project / ".inkproof-review")
    desk.init(relay.send(relay.create("初审"), None, REVIEW), None)
    round_id = desk.read()[0]["round"]
    state = desk.update(relay.reply, author(round_id, 1))
    cursor = relay.inbox(state)["cursor"]
    extra = {"requestId": "batch-002", "items": [{"id": "R2", "title": "新问题", "text": "第二条。"}]}
    wrong = ("0" if round_id[0] != "0" else "1") + round_id[1:]
    for invalid in [None, wrong]:
        for args in [("status",), ("inbox",), ("ack", str(cursor)), ("send", "-")]:
            data = extra if args[0] == "send" else None
            session(project, *args, round_id=invalid, packet=data, reject=True)
    assert desk.read() == (state, None)


def test_document_workspace_is_not_repurposed(tmp_path):
    project = tmp_path / "论文"
    desk = Workspace(project / ".inkproof-review")
    desk.init(*demo())
    original = desk.file.read_bytes()
    session(project, "open", "新主题", reject=True)
    session(project, "send", "-", round_id=desk.read()[0]["round"], packet=REVIEW, reject=True)
    assert desk.file.read_bytes() == original


def test_feedback_result_and_acceptance_across_processes(tmp_path):
    project = tmp_path / "试点班 研究"
    project.mkdir()
    round_id = session(project, "open", "成绩核对")["round"]
    desk = Workspace(project / ".inkproof-review", round_id)

    def run(*args, packet=None):
        return session(project, *args, round_id=round_id, packet=packet)

    sent = run("send", "-", packet=REVIEW)
    assert run("send", "-", packet=REVIEW) == sent
    (review,) = desk.read()[0]["items"][0]["messages"]
    note = author(round_id, review["seq"])
    posted = desk.update(relay.reply, note)
    assert desk.update(relay.reply, note) == posted
    inbox = run("inbox", "--wait", "1")
    assert run("inbox") == inbox
    (message,) = inbox["messages"]
    assert message["text"] == NOTE and message["kind"] == "request"
    assert message["seq"] == inbox["cursor"] and message["replyTo"] == review["seq"]
    result = {
        "id": "R1",
        "kind": "result",
        "replyTo": message["seq"],
        "text": "已改用分数差。",
        "before": "平均分由 72 分升至 78 分，提升了 6%。",
        "after": "平均分由 72 分升至 78 分，提高了 6 分。",
        "verification": "78 − 72 = 6。\n两个分数未改变。",
    }
    packet = {"requestId": "batch-002", "items": [result]}
    args = ("send", "-", "--ack", str(inbox["cursor"]))
    response = run(*args, packet=packet)
    assert run(*args, packet=packet) == response
    assert response["ack"] == message["seq"] and not run("inbox")["messages"]
    (item,) = run("status")["items"]
    _, _, change = item["messages"]
    assert result.items() <= (change | {"id": item["id"]}).items()
    desk.update(relay.reply, author(round_id, change["seq"], "accept", ""))
    (accepted,) = run("inbox")["messages"]
    assert accepted["kind"] == "accept" and accepted["replyTo"] == change["seq"]
    assert run("ack", str(accepted["seq"]))["ack"] == accepted["seq"]
    assert not run("inbox")["messages"]


def test_private_lan_qr_and_shutdown(tmp_path):
    """Use the real paired HTTPS server, bound strictly to loopback."""
    project = tmp_path / "新项目"
    project.mkdir()
    rid = session(project, "open", "新通道")["round"]
    folder = project / ".inkproof-review" / ACCESS_DIR
    cmd = [
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        str(SCRIPT),
        "--project",
        str(project),
        "--round",
        rid,
    ]
    opts = ["serve", "--lan", "--host", "127.0.0.1", "--port", "0"]
    log = tmp_path / "launch.txt"
    with log.open("w", encoding="utf-8") as out:
        proc = subprocess.Popen(cmd + opts, cwd=tmp_path, stdout=out, stderr=out)
    try:
        deadline = monotonic() + 15
        while not log.stat().st_size and proc.poll() is None and monotonic() < deadline:
            sleep(0.05)
        start = json.loads(log.read_text(encoding="utf-8"))
        assert (
            start["ready"] and start["minutes"] == 60 and "/pair/" not in log.read_text(encoding="utf-8")
        )
        assert fingerprint(Path(start["ca"])) == start["sha256"]
        png = Path(start["qr"])
        assert png.parent == folder
        first = png.read_bytes()
        assert first.startswith(b"\x89PNG")
        info = session(project, "info", "--lan", round_id=rid)
        assert info["url"] == start["url"] and "qr" not in info
        url = urlsplit(info["url"])
        assert url.hostname == "127.0.0.1" and url.scheme == "https"
        ctx = ssl.create_default_context(cafile=start["ca"])
        client = HTTPSConnection(url.hostname, url.port, context=ctx, timeout=5)
        try:
            client.request("GET", "/api/state")
            assert client.getresponse().status == 401
        finally:
            client.close()
        session(project, *opts, round_id=rid, reject=True)
        assert session(project, "pair", "--lan", round_id=rid) == start
        assert png.read_bytes() != first
        session(project, "info", "--remote", round_id=rid, reject=True)
        assert session(project, "stop", "--lan", round_id=rid)["stopping"]
        assert proc.wait(8) == 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(8)
    session(project, "pair", "--lan", round_id=rid, reject=True)
    assert session(project, "status", round_id=rid)["round"] == rid


def test_remote_reuse_does_not_print_or_reissue_credentials(tmp_path):
    """Use the readiness marker protocol only. No external network or login."""
    project = tmp_path / "外出"
    project.mkdir()
    rid = session(project, "open", "远程示例")["round"]
    folder = project / ".inkproof-review" / ACCESS_DIR
    folder.mkdir(exist_ok=True)
    origin = "https://inkproof-0000000000.fake-example.ts.net"
    marker = folder / "remote-origin"
    with remote._exclusive(folder):
        session(project, "info", "--remote", round_id=rid, reject=True)
        marker.write_text(origin, encoding="utf-8")
        info = session(project, "info", "--remote", round_id=rid)
        assert info == {"url": origin + "/", "ready": True}
        assert not (folder / "pairing.sqlite3").exists()
        result = session(project, "pair", "--remote", round_id=rid)
        assert result["minutes"] == 10 and result["url"] == info["url"]
        assert Path(result["qr"]).read_bytes().startswith(b"\x89PNG")
        assert "/pair/" not in json.dumps(result)
    marker.write_text(origin, encoding="utf-8")
    session(project, "pair", "--remote", round_id=rid, reject=True)
