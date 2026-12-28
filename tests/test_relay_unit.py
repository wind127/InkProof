"""Pure relay transitions. No files, service, or model."""

import json
from copy import deepcopy
from datetime import datetime, timedelta

import pytest

from inkproof import relay
from inkproof.errors import Conflict

ROUND = "a3d98416"
FIRST = {
    "requestId": "batch.01",
    "items": [
        {
            "id": "R1",
            "title": " 样本 ",
            "text": " 原样保留\r\n第二行  ",
            "context": "  正文\n",
            "location": " 第一章 ",
        },
        {"id": "R2", "title": "数据", "text": "复核数据", "kind": "review"},
    ],
}


def note(key="phone_0001", item="R1", after=1, kind="comment", text="  留言\n"):
    return {
        "action": "reply",
        "round": ROUND,
        "id": item,
        "clientId": key,
        "kind": kind,
        "text": text,
        "after": after,
    }


def follow(**changes):
    return {
        "id": "R1",
        "replyTo": 3,
        "kind": "result",
        "text": "按原要求删去该句",
        "before": " 一句话 ",
        "after": "",
        "verification": "再次核对第 3 页",
    } | changes


@pytest.fixture
def initial():
    return relay.create(" 测试工作区 ") | {"round": ROUND}


@pytest.fixture
def desk(initial):
    return relay.send(initial, None, FIRST)


@pytest.mark.parametrize("language", ["zh-CN", "en"])
def test_review_language_is_an_optional_per_reply_preference(desk, language):
    packet = note() | {"reviewLanguage": language}
    saved = relay.reply(desk, None, packet)
    (message,) = relay.inbox(saved)["messages"]
    assert message["reviewLanguage"] == language and message["text"] == packet["text"]
    assert relay.public(saved)["items"][0]["messages"][-1]["reviewLanguage"] == language
    assert language in relay.report(saved)
    assert relay.reply(saved, None, packet) is saved
    with pytest.raises(Conflict):
        relay.reply(saved, None, note())
    later = relay.reply(saved, None, note("phone_0002", after=3))
    assert "reviewLanguage" not in relay.inbox(later)["messages"][-1]


@pytest.mark.parametrize("invalid", [None, "", "auto", "en-US", {}, ["en"], 1])
def test_reply_rejects_unknown_languages(desk, invalid):
    with pytest.raises(ValueError, match="评审输出语言"):
        relay.reply(desk, None, note() | {"reviewLanguage": invalid})


def test_multi_item_submit_does_not_rewrite_or_mutate_its_inputs(initial):
    old = deepcopy(initial)
    packet = deepcopy(FIRST)
    saved = relay.send(initial, None, packet)
    assert packet == FIRST and old == initial
    view = relay.public(saved)
    assert set(view) == {"mode", "round", "name", "version", "ack", "items"}
    assert view["name"] == " 测试工作区 " and view["version"] == 1 and view["ack"] == 0
    first, second = view["items"]
    assert (
        first["title"] == " 样本 " and first["location"] == " 第一章 " and first["context"] == "  正文\n"
    )
    assert second["location"] == second["context"] == ""
    message = first["messages"][0]
    assert message["kind"] == "review" and message["from"] == "agent"
    assert message["text"] == " 原样保留\r\n第二行  "
    assert datetime.fromisoformat(message["created"].replace("Z", "+00:00")).utcoffset() == timedelta(0)
    assert [i["messages"][0]["seq"] for i in view["items"]] == [1, 2]
    assert relay.inbox(saved)["messages"] == []


def test_duplicate_request_after_reload_ack_and_later_messages(desk):
    author = relay.reply(desk, None, note())
    batch = {"requestId": "batch_02", "items": [follow()]}
    answered = relay.send(author, None, batch)
    saved = json.loads(json.dumps(relay.ack(answered, None, {"cursor": 3})))
    assert saved["version"] == 4
    assert relay.send(saved, None, FIRST) == saved
    assert relay.send(saved, None, batch) == saved
    assert relay.reply(saved, None, dict(reversed(list(note().items())))) == saved
    assert relay.ack(saved, None, {"cursor": 3}) == saved
    with pytest.raises(Conflict):
        relay.reply(saved, None, note(text="不同内容"))
    with pytest.raises(Conflict):
        relay.send(saved, None, batch | {"items": [follow(after="另一种修改")]})
    for output in (relay.public(saved), relay.inbox(saved, 0), relay.report(saved)):
        serialized = json.dumps(output, ensure_ascii=False)
        assert "batch_02" not in serialized and "phone_0001" not in serialized


def test_thread_local_head_and_global_inbox_with_interleaved_messages(desk):
    first = relay.reply(desk, None, note("phone_0002", "R2", 2, "agree", ""))
    second = relay.reply(first, None, note())
    third = relay.reply(second, None, note("phone_0003", "R2", 3, "question", "哪一页？"))
    assert [m["seq"] for m in relay.inbox(third)["messages"]] == [3, 4, 5]
    assert [m["replyTo"] for m in relay.inbox(third)["messages"]] == [2, 1, 3]
    assert relay.inbox(third)["messages"][1]["text"] == "  留言\n"
    assert relay.inbox(third, 4)["messages"][0]["title"] == "数据"
    assert relay.inbox(third)["cursor"] == 5
    assert relay.inbox(third, 5)["messages"] == [] and relay.inbox(third, 5)["cursor"] == 5
    with pytest.raises(ValueError):
        relay.inbox(third, 6)
    acked = relay.ack(third, None, {"cursor": 4})
    assert [m["seq"] for m in relay.inbox(acked)["messages"]] == [5]
    assert relay.ack(acked, None, {"cursor": 3}) == acked
    done = relay.ack(acked, None, {"cursor": 5})
    assert relay.inbox(done)["messages"] == [] and relay.inbox(done)["cursor"] == 5
    assert relay.inbox(done, 0)["messages"] == relay.inbox(third)["messages"]
    # A delayed reply to a previous author message remains threaded to it.
    delayed = relay.send(done, None, {"requestId": "late", "items": [follow(id="R2", kind="answer")]})
    assert delayed["items"][1]["messages"][-1]["replyTo"] == 3
    with pytest.raises(Conflict):
        relay.reply(third, None, note(key="phone_0004"))


def test_atomic_batch_and_cross_thread_or_forged_sender(desk):
    author = relay.reply(desk, None, note())
    original = deepcopy(author)
    for row in [
        follow(id="R2"),
        follow(replyTo=1),
        follow(replyTo=True),
        follow(replyTo=3.0),
        follow(kind="agree"),
        follow(**{"from": "author"}),
        follow(seq=42),
        follow(title="改标题"),
        follow(id="missing"),
        follow(replyTo=4),
        FIRST["items"][0],
    ]:
        with pytest.raises(ValueError):
            relay.send(author, None, {"requestId": "retry", "items": [follow(kind="plan"), row]})
        assert author == original
    batch = {"requestId": "retry", "items": [follow(kind="plan"), follow()]}
    result = relay.send(author, None, batch)
    assert [m["seq"] for m in result["items"][0]["messages"]] == [1, 3, 4, 5]
    assert result["items"][0]["messages"][-1]["after"] == ""
    accepted = relay.reply(result, None, note("phone_0002", "R1", 5, "accept", ""))
    assert accepted["version"] == 4
    returned = relay.reply(accepted, None, note("phone_0003", "R1", 6, "return", "还要再改"))
    assert [m["kind"] for m in relay.inbox(returned)["messages"]] == ["comment", "accept", "return"]
    with pytest.raises(ValueError):
        relay.reply(returned, None, note("phone_0004", "R2", 2, "accept", ""))


@pytest.mark.parametrize(
    "bad",
    [
        {"action": "send"},
        {"from": "agent"},
        {"round": None},
        {"kind": "result"},
        {"seq": 1},
        {"after": True},
        {"clientId": "short"},
        {"clientId": "a" * 81},
        {"clientId": "a" * 9 + "!"},
        {"text": "a" * 8001},
        {"text": "\ud800"},
        {"text": "\0"},
        {"kind": "accept", "text": ""},
        {"kind": "return"},
        {"kind": "question", "text": "   "},
        {"kind": "request", "text": ""},
        {"kind": "comment", "text": "\t"},
    ],
)
def test_invalid_replies(desk, bad):
    with pytest.raises(ValueError) as error:
        relay.reply(desk, None, note() | bad)
    assert not isinstance(error.value, Conflict)
    assert desk["version"] == 1


def test_round_and_ack_validation(desk):
    with pytest.raises(Conflict):
        relay.reply(desk, None, note() | {"round": "another"})
    author = relay.reply(desk, None, note(kind="reject", text="字" * 8000))
    assert len(relay.inbox(author)["messages"][0]["text"]) == 8000
    for cursor in (0, 1, 2, True, 3.0, "3", 4, None):
        with pytest.raises(ValueError):
            relay.ack(author, None, {"cursor": cursor})
    for after in (-1, True, 3.0, "3"):
        with pytest.raises(ValueError):
            relay.inbox(author, after)


def test_report_keeps_multiline_message_as_inert_markdown(desk):
    hostile = "<img src=a>\r\n\n![图](https://example.invalid/a)\n# 伪标题"
    state = relay.reply(desk, None, note(text=hostile))
    result = relay.send(state, None, {"requestId": "r", "items": [follow()]})
    report = relay.report(result)
    assert "    <img src=a>" in report and "\n    # 伪标题" in report
    assert "\n![图]" not in report and "\n# 伪标题" not in report
    assert "再次核对第 3 页" in report and "（空文本）" in report
    assert "回复 #3" in report and "回复 #1" in report
    assert "已确认收到至" in report and "已读至" not in report
