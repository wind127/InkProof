"""Versioned, append-only threads between the original agent and the author.

The workspace wraps each transition in one SQLite transaction. No model is
invoked here, and no message is an instruction to edit the original document.
"""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from datetime import datetime, timezone
from html import escape

from .errors import Conflict
from .languages import review_language

MAX_ITEMS = 500
MAX_MESSAGES = 10_000
MAX_CONTENT_BYTES = 16 * 1024**2
_AGENT = {"review": "评审", "answer": "答复", "plan": "修改计划", "result": "修改结果"}
_AUTHOR = {
    "agree": "同意",
    "reject": "不同意",
    "question": "提问",
    "comment": "留言",
    "request": "修改要求",
    "accept": "接受",
    "return": "退回",
}
_DETAILS = ("before", "after", "verification")


def _text(value, field, limit, *, optional=False):
    if not isinstance(value, str) or len(value) > limit or (not optional and not value.strip()):
        raise ValueError(f"{field} 须为{'非空、' if not optional else ''}不超过 {limit} 字的文本")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", value):
        raise ValueError(f"{field} 含有非法字符")
    return value


def _fields(obj, required, allowed=()):
    if not isinstance(obj, dict) or not required <= obj.keys() or obj.keys() - required - set(allowed):
        raise ValueError("消息字段不完整或包含未授权字段")


def _identifier(value, key="id"):
    pattern = {"requestId": r"[A-Za-z0-9_.:-]{1,128}", "clientId": r"[A-Za-z0-9_-]{8,80}"}
    if not isinstance(value, str) or not re.fullmatch(pattern.get(key, r"[A-Za-z0-9_-]{1,80}"), value):
        raise ValueError(f"{key} 格式无效")
    return value


def _check(state):
    if state.get("mode") != "relay":
        raise ValueError("请使用消息中转工作区")


def create(name: str) -> dict:
    return {
        "mode": "relay",
        "name": _text(name, "名称", 200),
        "version": 0,
        "ack": 0,
        "items": [],
        "_seq": 0,
        "_bytes": 0,
        "_requests": {},
        "_clients": {},
    }


def _begin(state, packet, table, key):
    """A retry is identified by the complete original payload, independent of JSON key order."""
    try:
        raw = json.dumps(
            packet, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    except (TypeError, ValueError, RecursionError):
        raise ValueError("消息格式无效") from None
    digest = hashlib.sha256(raw).hexdigest()
    prior = state[table].get(key)
    if prior is not None:
        if prior != digest:
            raise Conflict("该请求编号已用于不同内容，请刷新后重新提交")
        return None
    if state["_bytes"] + len(raw) > MAX_CONTENT_BYTES:
        raise ValueError("本轮消息内容超过上限，请新建工作区")
    new = deepcopy(state)
    new["_bytes"] += len(raw)
    new[table][key] = digest
    new["version"] += 1
    return new


def _append(state, item, sender, kind, text, **details):
    if state["_seq"] >= MAX_MESSAGES:
        raise ValueError("本轮消息过多，请新建工作区")
    state["_seq"] += 1
    item["messages"].append(
        {
            "seq": state["_seq"],
            "from": sender,
            "kind": kind,
            "text": text,
            "created": datetime.now(timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            **details,
        }
    )


def _authors(state):
    for item in state["items"]:
        for message in item["messages"]:
            if message["from"] == "author":
                yield item, message


def send(state, data, packet):
    """Post an atomic agent batch. A response must cite an author message in the same thread."""
    _check(state)
    _fields(packet, {"requestId", "items"})
    key = _identifier(packet["requestId"], "requestId")
    rows = packet["items"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ITEMS:
        raise ValueError(f"每批应包含 1 到 {MAX_ITEMS} 条消息")
    new = _begin(state, packet, "_requests", key)
    if new is None:
        return state
    threads = {item["id"]: item for item in new["items"]}
    authors = {msg["seq"]: item["id"] for item, msg in _authors(state)}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("消息应为 JSON 对象")
        ident = _identifier(row.get("id"))
        kind = row.get("kind", "review")
        text = _text(row.get("text"), "消息正文", 16_000)
        if kind == "review":
            _fields(row, {"id", "title", "text"}, ("kind", "location", "context"))
            if ident in threads:
                raise ValueError("条目编号已存在，请用答复、计划或结果回复作者")
            if len(threads) >= MAX_ITEMS:
                raise ValueError(f"本轮条目已达 {MAX_ITEMS} 条")
            item = {
                "id": ident,
                "title": _text(row["title"], "标题", 240),
                "location": _text(row.get("location", ""), "位置", 500, optional=True),
                "context": _text(row.get("context", ""), "上下文", 16_000, optional=True),
                "messages": [],
            }
            new["items"].append(item)
            threads[ident] = item
            _append(new, item, "agent", kind, text)
        else:
            _fields(row, {"id", "kind", "text", "replyTo"}, _DETAILS)
            if kind not in ("answer", "plan", "result") or ident not in threads:
                raise ValueError("仅可向已有条目发送答复、计划或结果")
            target = row["replyTo"]
            if type(target) is not int or authors.get(target) != ident:
                raise ValueError("replyTo 必须指向该条目下的作者消息")
            details = {k: _text(row[k], k, 16_000, optional=True) for k in _DETAILS if k in row}
            _append(new, threads[ident], "agent", kind, text, replyTo=target, **details)
    return new


def reply(state, data, packet):
    """Check the thread head, without blocking replies on unrelated threads."""
    _check(state)
    _fields(packet, {"action", "round", "id", "clientId", "kind", "text", "after"}, ("reviewLanguage",))
    preference = {}
    if "reviewLanguage" in packet:
        preference["reviewLanguage"] = review_language(packet["reviewLanguage"])
    if packet["action"] != "reply":
        raise ValueError("手机只能提交作者回复")
    if not isinstance(packet["round"], str) or not packet["round"]:
        raise ValueError("请提供本轮编号")
    if packet["round"] != state.get("round"):
        raise Conflict("工作区轮次已改变，请重新打开页面")
    key = _identifier(packet["clientId"], "clientId")
    new = _begin(state, packet, "_clients", key)
    # Successful retries are valid even after later messages have arrived.
    if new is None:
        return state
    ident = _identifier(packet["id"])
    item = next((i for i in new["items"] if i["id"] == ident), None)
    if item is None:
        raise ValueError("找不到该条目")
    kind = packet["kind"]
    if not isinstance(kind, str) or kind not in _AUTHOR:
        raise ValueError("作者回复类型无效")
    text = _text(packet["text"], "作者回复", 8_000, optional=kind in ("agree", "reject", "accept"))
    after = packet["after"]
    if type(after) is not int or after < 0:
        raise ValueError("after 应为该条目的最新消息序号")
    if item["messages"][-1]["seq"] != after:
        raise Conflict("该条目已有新消息，请刷新并核对后再回复")
    if kind in ("accept", "return") and not any(m["kind"] == "result" for m in item["messages"]):
        raise ValueError("收到修改结果后才能接受或退回")
    _append(new, item, "author", kind, text, replyTo=after, **preference)
    return new


def ack(state, data, packet):
    """Advance a single global watermark without invalidating pending phone replies."""
    _check(state)
    _fields(packet, {"cursor"})
    cursor = packet["cursor"]
    if type(cursor) is not int or not any(m["seq"] == cursor for _, m in _authors(state)):
        raise ValueError("cursor 必须是实际的作者消息序号")
    if cursor <= state["ack"]:
        return state
    return state | {"version": state["version"] + 1, "ack": cursor}


def public(state):
    _check(state)
    return {k: state[k] for k in ("mode", "round", "name", "version", "ack", "items")}


def inbox(state, after=None):
    _check(state)
    if after is None:
        after = state["ack"]
    if type(after) is not int or after < 0:
        raise ValueError("after 应为非负整数")
    rows = []
    cursor = state["ack"]
    for item, msg in _authors(state):
        cursor = max(cursor, msg["seq"])
        if msg["seq"] > after:
            row = {k: item[k] for k in ("id", "title", "location")}
            row.update({k: msg[k] for k in ("seq", "kind", "text", "created", "replyTo")})
            if "reviewLanguage" in msg:
                row["reviewLanguage"] = msg["reviewLanguage"]
            rows.append(row)
    if after > cursor:
        raise ValueError("after 超过本轮最新的作者消息序号")
    rows.sort(key=lambda row: row["seq"])
    result = {k: state[k] for k in ("round", "name", "version", "ack")}
    return result | {"cursor": cursor, "messages": rows}


def report(state) -> str:
    """Export the full exchange, excluding private retry identifiers and fingerprints."""
    _check(state)
    lines = ["# InkProof 手机审阅台 · 消息记录", ""]

    def field(label, value):
        # Indent every user-supplied line as literal Markdown, including empty
        # lines, to prevent links, images or fenced blocks becoming active.
        lines.extend([label, ""])
        lines.extend(
            "    " + part for part in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        )
        lines.append("")

    field("工作区", state["name"])
    lines.extend([f"版本 {state['version']} · 已确认收到至 {state['ack']}", ""])
    for item in state["items"]:
        lines.extend([f"## {escape(item['id'])}", ""])
        field("标题", item["title"])
        for key, label in (("location", "位置"), ("context", "上下文")):
            if item[key]:
                field(label, item[key])
        for msg in item["messages"]:
            sender = "作者" if msg["from"] == "author" else "Agent"
            title = (_AUTHOR if sender == "作者" else _AGENT)[msg["kind"]]
            ref = f" · 回复 #{msg['replyTo']}" if "replyTo" in msg else ""
            lines.extend([f"### #{msg['seq']} {sender} · {title}{ref}", "", msg["created"], ""])
            if msg["text"]:
                field("正文", msg["text"])
            if "reviewLanguage" in msg:
                field("评审输出语言", msg["reviewLanguage"])
            for key, label in (("before", "修改前"), ("after", "修改后"), ("verification", "验证")):
                if key in msg:
                    field(label, msg[key] or "（空文本）")
    return "\n".join(lines)
