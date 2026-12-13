"""Exercise the prefilled relay and its disposable local server."""

import json
from pathlib import Path

import pytest

from examples import preview
from inkproof import relay
from inkproof.store import Workspace


def test_prefilled_threads(tmp_path):
    desk = Workspace(tmp_path)
    preview.prepare(desk)
    state, data = desk.read()
    assert data is None
    assert relay.inbox(state)["messages"] == []
    first, *others = relay.public(state)["items"]
    assert first["id"] == "R1"
    review, request, result = first["messages"]
    assert [review["kind"], request["kind"], result["kind"]] == ["review", "request", "result"]
    assert request["replyTo"] == review["seq"]
    assert result["replyTo"] == request["seq"] == state["ack"]
    assert result["before"] == first["context"] == "试点班平均分由 72 分升至 78 分，提升了 6%。"
    assert result["after"] == "试点班平均分由 72 分升至 78 分，提高了 6 分。"
    assert result["verification"]
    sample = json.loads(Path(preview.__file__).with_name("relay.json").read_bytes())
    assert [item["id"] for item in others] == ["R2", "R3"]
    for item, source in zip(others, sample["items"], strict=True):
        assert all(item[key] == source[key] for key in ("title", "context", "location"))
        (message,) = item["messages"]
        assert message["text"] == source["text"]


@pytest.mark.parametrize(
    ("item_id", "kind", "text"),
    [
        ("R1", "accept", ""),
        ("R1", "return", "请再核对"),
        ("R2", "question", "为什么？"),
        ("R3", "comment", "已看"),
    ],
)
def test_preview_feedback_stays_in_the_inbox(tmp_path, item_id, kind, text):
    desk = Workspace(tmp_path)
    preview.prepare(desk)
    state, _ = desk.read()
    item = next(row for row in state["items"] if row["id"] == item_id)
    after = item["messages"][-1]["seq"]
    desk.update(
        relay.reply,
        {
            "action": "reply",
            "round": state["round"],
            "id": item_id,
            "clientId": "test-reply",
            "kind": kind,
            "text": text,
            "after": after,
        },
    )
    (reply,) = relay.inbox(desk.read()[0])["messages"]
    assert (reply["id"], reply["kind"], reply["text"], reply["replyTo"]) == (item_id, kind, text, after)


def test_ctrl_c_removes_preview_workspace(monkeypatch, capsys):
    roots = []

    def interrupt(web):
        assert web.server_address[0] == "127.0.0.1" and web.server_port > 0
        assert web.jobs is None and web.pairing is None
        assert web.workspace.file.is_file()
        roots.append(web.workspace.root)
        lines = capsys.readouterr().out.splitlines()
        assert web.link() in lines
        assert "不会自动回信" in "".join(lines)
        raise KeyboardInterrupt

    monkeypatch.setattr(preview.ReviewServer, "serve_forever", interrupt)
    preview.main()
    (root,) = roots
    assert not root.exists()
