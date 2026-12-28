"""CLI and two independent web clients, including real files and scoped requests."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from threading import Thread

import pytest

from inkproof import engine
from inkproof.cli import main
from inkproof.demo import demo
from inkproof.server import ReviewServer
from inkproof.store import Workspace


@contextmanager
def web(desk):
    with ReviewServer(desk, port=0) as server:
        worker = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join(5)


def request(server, api="state", payload=None, token=None):
    client = HTTPConnection("127.0.0.1", server.server_port, timeout=4)
    headers = {"Authorization": "Bearer " + (server.token if token is None else token)}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload, ensure_ascii=False).encode()
    client.request(
        "POST" if body else "GET",
        api if api.startswith("/") else "/api/" + api,
        body=body,
        headers=headers,
    )
    result = client.getresponse()
    data = result.read()
    client.close()
    assert result.getheader("Cache-Control") == "no-store"
    if result.getheader("Content-Type").startswith("application/json"):
        return result.status, json.loads(data)
    return result.status, data


def test_codex_author_roundtrip(tmp_path, monkeypatch, capsys):
    def check_prompt(view, command, field):
        for key in ("prompt", "promptEn"):
            prompt = view[key]
            prefix = f'inkproof -w "第 2 轮" --round {desk.read()[0]["round"]} '
            assert prefix + "context" in prompt and prefix + command + " -" in prompt
            example = json.loads(prompt[prompt.index("{") : prompt.rindex("}") + 1])
            assert example["version"] == view["version"] and example[field][0]["id"] == "R1"

    monkeypatch.chdir(tmp_path)
    original = tmp_path / "论文.md"
    raw = "# 第四章\r\n模型显著提升。".encode()
    original.write_bytes(raw)
    desk = Workspace("第 2 轮")
    args = ["-w", "第 2 轮"]
    assert main([*args, "init", original.name]) == 0
    assert main([*args, "init", original.name]) == 1
    assert main([*args, "--round", "another", "context"]) == 1
    capsys.readouterr()
    assert main([*args, "context"]) == 0
    blocks = json.loads(capsys.readouterr().out)["blocks"]
    assert blocks[-1]["id"] == "L2"
    with web(desk) as server:
        check_prompt(request(server)[1], "reviews", "reviews")
        args += ["--round", desk.read()[0]["round"]]
        review = {
            "id": "A",
            "block": "L2",
            "before": "显著提升",
            "title": "有检验吗？",
            "reason": "只有一组数据",
            "suggestion": "去掉显著",
            "severity": "major",
        }
        packet = tmp_path / "packet.json"

        def submit(cmd, obj):
            packet.write_text(json.dumps(obj), encoding="utf-8-sig")
            return main([*args, cmd, packet.name])

        assert submit("reviews", {"version": 1, "reviews": [review]}) == 0
        assert request(server)[1]["items"][0]["location"].startswith("第四章")
        decision = dict(action="decide", version=2, decision="custom", id="A", note="保留原始数值")
        status, current = request(server, "action", decision)
        assert status == 200
        check_prompt(current, "propose", "changes")
        assert request(server, "action", decision)[0] == 409
        capsys.readouterr()
        assert main([*args, "context"]) == 0
        context = json.loads(capsys.readouterr().out)
        assert context["tasks"][0]["note"] == decision["note"]
        candidate = {"id": "A", "block": "L2", "before": "显著提升", "after": "略有提升"}
        assert submit("propose", {"version": 2, "changes": [candidate]}) == 1
        assert submit("propose", {"version": 3, "changes": [candidate]}) == 0
        assert request(server, "export?version=4")[0] == 400
        verify = dict(action="verify", version=4, id="A", verdict="return", feedback="只去掉显著")
        assert request(server, "action", verify)[0] == 200
        assert submit("propose", {"version": 5, "changes": [candidate | {"after": "提升"}]}) == 0
        assert (
            request(server, "action", verify | {"verdict": "accept", "version": 6, "feedback": ""})[0]
            == 200
        )
        assert request(server, "export?version=6")[0] == 409
        assert request(server, "export")[0] == 400
        expected = raw.replace("显著".encode(), b"")
        assert request(server, "export?version=7") == (200, expected)
        report = request(server, "report")[1].decode()
        assert "只去掉显著" in report and "略有提升" in report
        assert main([*args, "export", original.name]) == 1
        assert main([*args, "export", "副本.md"]) == 0
        assert main([*args, "export", "副本.docx"]) == 1
        assert main([*args, "report", "记录.md"]) == 0
        assert (tmp_path / "副本.md").read_bytes() == expected
        assert original.read_bytes() == raw
        assert request(server, "action", decision | {"version": 7, "decision": "reject"})[0] == 200
        assert request(server, "export?version=8")[0] == 400
        original.write_bytes(raw + b"!")
        assert request(server)[0] == 409
        assert main([*args, "export", "stale.md"]) == 1


def test_access_demo_and_stale_tab(tmp_path):
    desk = Workspace(tmp_path)
    desk.init(*demo())
    assert (tmp_path / ".gitignore").read_text().strip() == "/inkproof.sqlite3*"
    with web(desk) as server:
        assert server.link().endswith("#token=" + server.token)
        for api in ("state", "export?version=1", "report"):
            assert request(server, api, token="")[0] == 401
        assert request(server, "action", {"action": "simulate"}, token="old")[0] == 401
        assert request(server, "/inkproof.sqlite3")[0] == 404
        assert request(server, "/app.js")[0] == 200
        assert request(server, "/i18n.js")[0] == request(server, "/server-text.js")[0] == 200
        assert request(server, "/style.css")[0] == 200
        assert b"app.js" in request(server, "/")[1]
        bad = {"version": 1, "action": "decide", "id": "R1", "decision": "custom", "note": " "}
        assert request(server, "action", bad)[0] == 400
        assert request(server, "action", bad | {"note": "!" * 2048})[0] == 400
        assert request(server, "action", bad | {"note": "!" * 34000})[0] == 413
        a = bad | {"decision": "agree"}

        def change(row):
            return request(server, "action", a | {"id": row})[0]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(change, ["R1", "R2"])) == [200, 409]
        code, result = request(server, "action", {"action": "simulate", "version": 2})
        assert code == 200
        assert len(result["extras"]) == 1 and sum(bool(i["draft"]) for i in result["items"]) == 1
        assert request(server, "action", {"action": "dismiss", "id": "X1", "version": 3})[1]["extras"][
            0
        ]["dismissed"]
        old = server.token
    with web(Workspace(tmp_path)) as server:
        assert request(server, token=old)[0] == 401
        assert request(server)[1]["version"] == 4


def test_malformed_review_and_duplicate_change():
    state, data = demo()
    issue = state["items"][0]
    for invalid in (
        {"severity": "unknown"},
        {"id": "X1"},
        {"before": " "},
        {"id": "a/b"},
        {"title": "\0"},
    ):
        with pytest.raises(ValueError):
            engine.add_reviews(state, data, {"version": 1, "reviews": [issue | {"id": "R9"} | invalid]})
    state = engine.act(state, data, {"version": 1, "action": "decide", "decision": "agree", "id": "R1"})
    with pytest.raises(ValueError):
        engine.propose(state, data, {"version": 2, "changes": [issue]})
    edit = issue | {"after": "这句话改短了。"}
    new = engine.propose(state, data, {"version": 2, "changes": [edit, edit]})
    assert len(new["extras"]) == 1 and state["items"][0]["draft"] is None
    assert engine.public(new)["items"][0]["draft"]["after"] == edit["after"]
    assert not engine.context(new, data)["tasks"]


@pytest.mark.parametrize("name", ["论文.tex", "论文.latex"])
def test_chapter_name(name):
    data = "\\chapter{研究结论}\n本研究证明了".encode()
    state = engine.create(
        name,
        data,
        [
            {
                "block": "L2",
                "before": "证明",
                "id": "R1",
                "reason": "缺少实验",
                "title": "推断",
                "suggestion": "谨慎",
            }
        ],
    )
    assert state["items"][0]["location"].startswith("研究结论")
