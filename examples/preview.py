"""Run a disposable, loopback-only preview with python -m examples.preview."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from inkproof import relay
from inkproof.server import ReviewServer
from inkproof.store import Workspace


def prepare(desk: Workspace) -> None:
    desk.init(relay.create("预填示例 · 不自动回信"), None)
    review = {
        "id": "R1",
        "title": "平均分提高了 6%，还是 6 分？",
        "location": "第 4 章 · 4.1 试点班成绩",
        "context": "试点班平均分由 72 分升至 78 分，提升了 6%。",
        "text": "两次平均分相差 6 分。以 72 分为基准，相对增幅约为 8.33%。建议直接写分差。",
    }
    sample = json.loads(Path(__file__).with_name("relay.json").read_bytes())
    others = [item | {"id": f"R{i}"} for i, item in enumerate(sample["items"], 2)]
    state = desk.update(relay.send, {"requestId": "preview-review", "items": [review, *others]})
    request = {
        "action": "reply",
        "round": state["round"],
        "id": "R1",
        "clientId": "preview-request",
        "kind": "request",
        "text": "请写成提高了 6 分，保留两次平均分，不加百分比。",
        "after": state["items"][0]["messages"][-1]["seq"],
    }
    cursor = relay.inbox(desk.update(relay.reply, request))["cursor"]
    desk.update(relay.ack, {"cursor": cursor})
    result = {
        "id": "R1",
        "kind": "result",
        "replyTo": cursor,
        "text": "已改为分差，保留了两次平均分。",
        "before": review["context"],
        "after": "试点班平均分由 72 分升至 78 分，提高了 6 分。",
        "verification": "78 − 72 = 6。已核对示例中的两个分数，未改动任何论文文件。",
    }
    desk.update(relay.send, {"requestId": "preview-result", "items": [result]})


def main() -> None:
    with TemporaryDirectory(prefix="inkproof-preview-") as folder:
        desk = Workspace(folder)
        prepare(desk)
        with ReviewServer(desk, "127.0.0.1", 0) as web:
            print("本机试玩 · 三条预填示例。可以发送反馈，示例不会自动回信。")
            print("按 Ctrl+C 停止并清除临时工作区。请在本机浏览器打开完整链接，勿转发。")
            print(web.link(), flush=True)
            try:
                web.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
