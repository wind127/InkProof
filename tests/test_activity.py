"""End-of-job summaries use a private, disposable workspace and fake runners."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from threading import Event, current_thread
from unittest.mock import Mock

import pytest
from test_codex_http import complete, post, web
from test_roundtrip import request

from inkproof import automation, engine
from inkproof.cli import main
from inkproof.store import Workspace

SECRET = "从不应出现在历史摘要中的内容"
REVIEW = {
    "block": "L1",
    "before": "显著",
    "title": "统计依据",
    "reason": "没有检验结果",
    "suggestion": "去掉显著",
    "severity": "major",
}


@pytest.fixture
def desk(tmp_path):
    data = f"实验显著提高准确率。{SECRET}".encode()
    desk = Workspace(tmp_path / "测试")
    desk.init(engine.create("合成样稿.md", data, []), data)
    return desk


def test_activity_survives_restart_but_job_does_not(desk, monkeypatch, capsys):
    monkeypatch.setattr(automation, "BATCH_ITEMS", 2)
    generated = [REVIEW | {"before": text} for text in ("显著", "实验", "准确率", "不存在的引文")]
    draft = {
        "changes": [
            {"id": "R1", "after": "略微", "comment": SECRET},
            {"id": "R2", "after": "实验", "comment": "重复原文，应隔离"},
        ],
        "skipped": [],
    }
    skipped = {"changes": [], "skipped": [{"id": "R3", "reason": SECRET}]}
    runner = Mock(side_effect=[{"reviews": generated}, draft, skipped])
    with web(desk, runner) as server:
        assert request(server)[1]["codex"]["recent"] == []
        assert post(server, "review", 1) == 202
        complete(server)
        for version, ident in enumerate(["R1", "R2", "R3"], start=2):
            decision = {"action": "decide", "id": ident, "decision": "agree", "version": version}
            assert request(server, "action", decision)[0] == 200
        assert post(server, "revise", 5) == 202
        recent = complete(server)["recent"]
        assert request(server)[1]["codex"]["recent"] == recent
    assert len(recent) == 2 and runner.call_count == 3
    assert SECRET not in json.dumps(recent, ensure_ascii=False)
    assert main(["-w", str(desk.root), "tasks"]) == 0
    output = capsys.readouterr().out
    assert "试改" in output and "评审" in output and "隔离 1 处" in output
    assert output.index("v6") < output.index("v2") and SECRET not in output
    for row in recent:
        start = datetime.fromisoformat(row.pop("started"))
        end = datetime.fromisoformat(row.pop("ended"))
        assert start.utcoffset() == end.utcoffset() == timedelta(0)
        assert start <= end
    assert recent == [
        dict(kind="revise", status="done", version=6, batches=2, added=1, skipped=1, excluded=1),
        dict(kind="review", status="done", version=2, batches=1, added=3, skipped=1, excluded=0),
    ]
    again = Mock()
    with web(Workspace(desk.root), again) as server:
        job = request(server, "codex")[1]
        assert job["status"] == "idle" and not job["jobId"] and not job["skipped"]
        assert [row["version"] for row in job["recent"]] == [6, 2]
        again.assert_not_called()


def test_empty_and_failed_jobs_do_not_change_version_and_only_twenty_are_kept(desk):
    before = desk.read()
    outcomes = [RuntimeError(SECRET) if i % 3 == 0 else {"reviews": []} for i in range(22)]
    expected = []
    with web(desk, Mock(side_effect=outcomes)) as server:
        for result in outcomes:
            assert post(server, "review", 1) == 202
            status = "failed" if isinstance(result, Exception) else "done"
            job = complete(server, status)
            expected.insert(0, status)
            assert [r["status"] for r in job["recent"]] == expected[:20]
    assert desk.read() == before
    with closing(sqlite3.connect(desk.file)) as db:
        stored = db.execute("SELECT * FROM codex_activity").fetchall()
    assert len(stored) == 20 and SECRET not in str(stored)
    assert all(r["version"] == 1 and r["added"] == 0 for r in desk.recent_activity())


def test_unusable_activity_table_cannot_turn_success_into_a_retry(desk):
    with closing(sqlite3.connect(desk.file)) as db:
        db.execute("CREATE TABLE codex_activity (unrelated INTEGER)")
    run = Mock(return_value={"reviews": [REVIEW]})
    with web(desk, run) as server:
        assert post(server, "review", 1) == 202
        assert complete(server)["recent"] == []
        assert request(server)[1]["version"] == 2
        assert post(server, "review", 1) == 409
    run.assert_called_once()
    assert len(desk.read()[0]["items"]) == 1


def test_history_failure_after_commit_does_not_duplicate_the_result(desk, monkeypatch):
    save = desk.record_activity

    def interrupted(*args):
        save(*args)
        raise RuntimeError("history cleanup failed")

    monkeypatch.setattr(desk, "record_activity", interrupted)
    with web(desk, Mock(return_value={"reviews": [REVIEW]})) as server:
        assert post(server, "review", 1) == 202
        job = complete(server)
        assert [row["status"] for row in job["recent"]] == ["done"]
        assert job["version"] == 2


def test_closed_job_never_commits_a_late_reply(desk):
    started, release = Event(), Event()
    workers = []

    def pause(prompt, schema):
        workers.append(current_thread())
        started.set()
        assert release.wait(5)
        return {"reviews": [REVIEW]}

    before = desk.read()
    jobs = automation.CodexJobs(desk, enabled=True, runner=pause)
    try:
        jobs.start({"kind": "review", "version": 1})
        assert started.wait(3)
        assert jobs.status()["recent"] == []
        jobs.close()
    finally:
        release.set()
    workers[0].join(3)
    assert not workers[0].is_alive()
    assert desk.read() == before and desk.recent_activity() == []
