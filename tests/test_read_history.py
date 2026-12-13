"""Read saved author history from disposable workspaces through both auth modes."""

import ssl
from copy import deepcopy
from datetime import datetime, timedelta

import pytest
from test_pairing_http import HOST, https, pair
from test_roundtrip import request, web

from inkproof import engine
from inkproof.store import Workspace
from inkproof.tls import local_certificate


def new_review():
    data = "模型显著提升。".encode()
    row = {"block": "L1", "title": "评语", "reason": "证据", "suggestion": "建议"}
    reviews = [row | {"id": "R1", "before": "显著"}, row | {"id": "R2", "before": "提升"}]
    return engine.create("论文.md", data, reviews), data


@pytest.fixture
def desk(tmp_path):
    state, data = new_review()
    source = tmp_path / "论文.md"
    source.write_bytes(data)
    workspace = Workspace(tmp_path / "本轮")
    workspace.init(state, data, source)
    return workspace


def decide(desk, version, item="R1", note="仅保留数据"):
    return desk.update(
        engine.act,
        {
            "action": "decide",
            "version": version,
            "id": item,
            "decision": "custom",
            "note": note,
        },
    )


def replacement(after, comment):
    return {"id": "R1", "block": "L1", "before": "显著", "after": after, "comment": comment}


def test_reopen_preserves_prior_proposals_notes_and_empty_deletion(desk):
    decide(desk, 1)
    desk.update(engine.propose, {"version": 2, "changes": [replacement("稍有", "第一版说明")]})
    desk.update(
        engine.act,
        {
            "action": "verify",
            "version": 3,
            "id": "R1",
            "verdict": "return",
            "feedback": "删除副词",
        },
    )
    desk.update(engine.propose, {"version": 4, "changes": [replacement("", "第二版说明")]})
    desk.update(engine.act, {"action": "verify", "version": 5, "id": "R1", "verdict": "accept"})
    reopened = Workspace(desk.root)
    with web(reopened) as server:
        assert "history" not in request(server)[1]
        status, page = request(server, "history?version=6")
        assert status == 200 and page["version"] == 6 and page["total"] == 5
        rows = page["entries"]
        assert [entry["version"] for entry in rows] == [6, 5, 4, 3, 2]
        assert [entry["after"] for entry in rows] == [None, "", None, "稍有", None]
        assert [entry["comment"] for entry in rows] == ["", "第二版说明", "", "第一版说明", ""]
        assert [entry["event"] for entry in rows] == [
            "已接受",
            "提交试改",
            "退回重改",
            "提交试改",
            "附条件试改",
        ]
        assert rows[2]["feedback"] == "删除副词"
        assert all(r["note"] == "仅保留数据" for r in rows)
        for row in rows:
            assert datetime.fromisoformat(row["time"].replace("Z", "+00:00")).utcoffset() == timedelta(0)
        report = request(server, "report?version=6")[1].decode()
        for phrase in ("第一版说明", "第二版说明", "删除选文", "删除副词"):
            assert phrase in report
    # Filtering the public timeline must not erase snapshots in the database.
    saved = reopened.read()[0]
    assert saved["history"][2]["after"] == "稍有"
    assert saved["history"][4]["after"] == ""


def test_page_and_id_filter_apply_before_offset(desk):
    state, data = desk.read()
    for index in range(65):
        state = engine.act(
            state,
            data,
            {
                "version": state["version"],
                "action": "decide",
                "id": "R1" if not index % 2 else "R2",
                "decision": "custom",
                "note": f"备注 {index}",
            },
        )
    # Persist all 65 generated actions in one local transaction.
    desk.update(lambda old, source, payload: state, {})
    with web(desk) as server:
        pages = [request(server, f"history?version=66&offset={i}")[1] for i in (0, 30, 60, 99)]
        assert [len(p["entries"]) for p in pages] == [30, 30, 5, 0]
        assert all(p["total"] == 65 for p in pages)
        assert [r["version"] for p in pages for r in p["entries"]] == list(range(66, 1, -1))
        filtered = request(server, "history?version=66&id=R1&offset=30")[1]
        assert filtered["total"] == 33
        assert [r["note"] for r in filtered["entries"]] == ["备注 4", "备注 2", "备注 0"]
        assert request(server, "history?version=66&id=unknown") == (
            200,
            {"version": 66, "total": 0, "entries": []},
        )
        decide(desk, 66)
        assert request(server, "history?version=66&offset=30")[0] == 409


def test_legacy_history_has_no_invented_times_or_comments(tmp_path):
    state, data = new_review()
    state = engine.act(state, data, {"id": "R1", "version": 1, "action": "decide", "decision": "agree"})
    state = engine.propose(
        state, data, {"version": 2, "changes": [replacement("有所", "仅见于当前草稿")]}
    )
    for row in state["history"]:
        row.pop("comment")
        row.pop("time")
    snapshot = deepcopy(state)
    desk = Workspace(tmp_path)
    desk.init(state, data)
    saved, _ = desk.read()
    entries = engine.history(saved)["entries"]
    assert entries[0]["after"] == "有所"
    assert all(e["time"] is None and e["comment"] == "" for e in entries)
    assert "仅见于当前草稿" in engine.report(saved)
    assert saved["history"] == snapshot["history"]


def test_same_version_batch_and_dismissed_extra(desk):
    decide(desk, 1)
    decide(desk, 2, "R2")
    changes = [
        replacement("略有", "说明"),
        {"id": "R2", "block": "L1", "before": "提升", "after": "提高"},
        replacement("不显示", "重复提交"),
    ]
    desk.update(engine.propose, {"version": 3, "changes": changes})
    state = desk.update(engine.act, {"version": 4, "action": "dismiss", "id": "X1"})
    assert state["extras"][0]["dismissed"] and state["version"] == 5
    with web(desk) as server:
        page = request(server, "history?version=5")[1]
        assert [r["id"] for r in page["entries"]] == ["X1", "R2", "R1", "R2", "R1"]
        assert [r["version"] for r in page["entries"]] == [5, 4, 4, 3, 2]
        dismissed = request(server, "history?version=5&id=X1")[1]
        assert dismissed["total"] == 1
        (row,) = dismissed["entries"]
        assert row["event"] == "排除计划外改动"
        assert row["note"] == row["feedback"] == "" and row["after"] is None
        assert "排除计划外改动" in request(server, "report")[1].decode()


def test_query_requires_current_version_and_authorization(desk):
    with web(desk) as server:
        assert request(server, "history?version=1") == (200, {"version": 1, "total": 0, "entries": []})
        decide(desk, 1)
        assert request(server, "history?version=1")[0] == 409
        for query in (
            "",
            "offset=0",
            "version=",
            "version=abc",
            "version=2&version=1",
            "version=2&offset=-1",
            "version=2&offset=0.5",
            "version=2&offset=",
            "version=2&id=",
            "version=2&id=R1&id=R2",
            "version=2&limit=100",
        ):
            assert request(server, "history?" + query)[0] == 400
        for query in ("", "?version=1", "?version=2&id=R1"):
            status, result = request(server, "history" + query, token="bad")
            assert status == 401 and "仅保留数据" not in str(result)
        (desk.root.parent / "论文.md").write_bytes(b"changed")
        assert request(server, "history?version=2")[0] == 409


def test_history_checks_paired_phone_on_each_request(desk, tmp_path):
    decide(desk, 1)
    cert, key, ca = local_certificate(tmp_path / "test-cert", HOST)
    with https(desk, ((cert, key), ssl.create_default_context(cafile=str(ca)))) as (server, send):
        route = "/api/history?version=2&id=R1"
        assert send(route)[0] == 401
        cookie = pair(send, server.pairing.issue())
        status, payload, _ = send(route, cookie=cookie)
        assert status == 200 and payload["entries"][0]["note"] == "仅保留数据"
        server.pairing.revoke("all")
        assert send(route, cookie=cookie)[0] == 401
