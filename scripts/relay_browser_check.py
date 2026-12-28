"""Exercise a real phone-sized relay page and an independent workspace client."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from inkproof import relay
from inkproof.server import ReviewServer
from inkproof.store import Workspace

ISSUE = {
    "id": "R1",
    "title": "导出后，用户去哪里找文件？",
    "text": "当前提示没有说明文件保存在哪里。建议补上下载目录，减少用户查找文件的时间。",
    "location": "设置页 · 导出提示",
    "context": "导出成功。",
}
NOTE = "保留“导出成功”，加上下载目录。不要打开新窗口。"
RESULT = {
    "id": "R1",
    "kind": "result",
    "text": "已在成功提示中补充保存位置，导出操作保持不变。",
    "before": ISSUE["context"],
    "after": "导出成功。请在“下载”文件夹中查看。",
    "verification": "已检查导出流程，未打开新窗口。",
}


def capture(page, screenshots, step):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), step
    for selector in ("#relay", "#relay-thread", "#relay-editor"):
        assert page.locator(selector).evaluate("el => el.scrollWidth <= el.clientWidth + 1"), (
            step,
            selector,
        )
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=screenshots / f"relay-{step}.png", animations="disabled")


def exchange(page, server, screenshots):
    agent = Workspace(server.workspace.root)

    def inbox():
        return relay.inbox(agent.read()[0])["messages"]

    page.goto(server.link())
    expect(page.locator("#relay-title")).to_contain_text(ISSUE["title"])
    assert "#" not in page.url
    thread = page.locator("#relay-thread")
    editor = page.locator("#relay-text")
    send = page.locator("#relay-send")
    expect(thread).to_contain_text(ISSUE["text"])
    expect(page.locator("#relay-context blockquote")).to_have_text(ISSUE["context"])
    editor.fill(NOTE)
    expect(page.locator("#relay-status")).to_contain_text("已暂存")
    page.reload()
    expect(editor).to_have_value(NOTE)
    page.locator('#relay-intents [data-kind="agree"]').click()
    assert not inbox(), "Choosing an intent must not submit a draft"
    capture(page, screenshots, "feedback")
    send.click()
    expect(editor).to_have_value("")
    expect(thread).to_contain_text(NOTE)
    (message,) = inbox()
    assert (message["id"], message["kind"], message["text"]) == ("R1", "agree", NOTE)

    agent.update(relay.ack, {"cursor": message["seq"]})
    assert not inbox()
    answer = {"id": "R1", "kind": "answer", "replyTo": message["seq"], "text": "可以，只改提示文字。"}
    result = RESULT | {"replyTo": message["seq"]}
    state = agent.update(relay.send, {"requestId": "batch-002", "items": [answer, result]})
    result_seq = state["items"][0]["messages"][-1]["seq"]
    # The phone must receive the result without a refresh or a second submission.
    expect(thread).to_contain_text(RESULT["text"], timeout=15_000)
    expect(thread).to_contain_text(answer["text"])
    expect(thread.locator(f'[data-seq="{message["seq"]}"]')).to_contain_text("工作区已收")
    expect(thread).to_contain_text(RESULT["verification"])
    expect(thread.locator(".r-changes p")).to_have_text([RESULT["before"], RESULT["after"]])
    accept = page.locator('#relay-intents [data-kind="accept"]')
    expect(accept).to_be_visible()
    capture(page, screenshots, "result")
    accept.click()
    assert not inbox()
    with page.expect_response(lambda r: r.request.method == "POST") as response:
        send.click()
    assert response.value.ok
    (receipt,) = inbox()
    assert (receipt["id"], receipt["kind"]) == ("R1", "accept")
    assert receipt["seq"] > result_seq and receipt["replyTo"] == result_seq
    accepted = thread.locator(f'[data-seq="{receipt["seq"]}"]')
    expect(accepted).to_contain_text("验收通过")
    page.set_viewport_size({"width": 320, "height": 640})
    page.reload()
    expect(editor).to_have_value("")
    expect(thread).to_contain_text(RESULT["verification"])
    expect(accepted).to_be_in_viewport()
    assert inbox() == [receipt], "Reload must not send another acceptance"
    capture(page, screenshots, "accepted-small")

    # Arriving replies cannot silently change which message an unsent draft will address.
    question = "上面的改动在手机端也验证过吗？"
    editor.fill(question)
    page.locator('#relay-intents [data-kind="question"]').click()
    answer = {"id": "R1", "kind": "answer", "replyTo": receipt["seq"], "text": "已收到确认。"}
    other = {"id": "R2", "title": "第二条 <em>标签</em>", "text": "另一条独立意见。"}
    state = agent.update(relay.send, {"requestId": "batch-003", "items": [answer, other]})
    expect(page.locator("#relay-confirm")).to_be_visible(timeout=15_000)
    expect(send).to_be_disabled()
    expect(editor).to_have_value(question)
    page.locator("#relay-list").click()
    page.locator('[data-relay-id="R2"]').click()
    expect(page.locator("#relay-title")).to_have_text(other["title"])
    expect(page.locator("#relay-title em")).to_have_count(0)
    expect(editor).to_have_value("")
    page.locator("#relay-prev").click()
    expect(editor).to_have_value(question)
    page.locator("#relay-confirm").click()
    with page.expect_response(lambda r: r.request.method == "POST"):
        send.click()
    followup = inbox()[-1]
    assert followup["kind"] == "question" and followup["text"] == question
    assert followup["replyTo"] == state["items"][0]["messages"][-1]["seq"]
    # Highlight separate edits, including Unicode, without marking the text between them.
    plan = {
        "id": "R1",
        "kind": "plan",
        "replyTo": followup["seq"],
        "text": "其他文案保持不变。",
        "before": "甲版📄 <中间不变> 旧标题",
        "after": "乙版📄 <中间不变> 新标题",
    }
    agent.update(relay.send, {"requestId": "batch-004", "items": [plan]})
    page.locator("#relay-refresh").click()
    last = thread.locator(".r-changes").last
    expect(last.locator("p")).to_have_text([plan["before"], plan["after"]])
    expect(last.locator("del")).to_have_text(["甲", "旧"])
    expect(last.locator("ins")).to_have_text(["乙", "新"])
    agent.update(relay.ack, {"cursor": followup["seq"]})
    reconnect(page, inbox, screenshots)


def reconnect(page, inbox, screenshots):
    """Disconnect just this browser context, leaving the workspace online."""
    editor = page.locator("#relay-text")
    send = page.locator("#relay-send")
    status = page.locator("#relay-status")
    thread = page.locator("#relay-thread")
    offline = page.context.set_offline
    posts = []

    def remember(request):
        if request.url.endswith("/api/action") and request.method == "POST":
            posts.append(request.post_data_json)

    page.on("request", remember)

    # An explicit send survives losing connectivity before the server receives it.
    queued = "请保留中间的说明。"
    page.locator("#language-button").click()
    page.locator("#review-language").select_option("en")
    page.locator("#language-save").click()
    offline(True)
    editor.fill(queued)
    send.click()
    expect(status).to_contain_text("等待重连")
    expect(send).to_be_disabled()
    expect(editor).to_have_value(queued)
    assert not inbox()
    capture(page, screenshots, "offline")
    # Changing preferences after sending must not change the packet on retry.
    page.locator("#language-button").click()
    page.locator("#review-language").select_option("")
    page.locator("#language-save").click()
    offline(False)
    expect(editor).to_have_value("", timeout=15_000)
    expect(thread).to_contain_text(queued)
    (first,) = inbox()
    assert (first["id"], first["text"]) == ("R1", queued)
    assert first["reviewLanguage"] == "en"
    assert len(posts) == 2 and posts[0] == posts[1], "Retry must reuse the original clientId and body"

    # Deliver the POST to the real server, then lose only its response.
    def drop_response(route):
        response = route.fetch(timeout=5000)
        assert response.ok
        offline(True)
        route.abort()

    lost = "请再看一下文件名。"
    page.route("**/api/action", drop_response, times=1)
    editor.fill(lost)
    send.click()
    expect(status).to_contain_text("等待重连")
    expect(editor).to_have_value(lost)
    previous, second = inbox()
    assert previous == first and second["text"] == lost and second["replyTo"] == first["seq"]
    assert "reviewLanguage" not in second
    offline(False)
    expect(editor).to_have_value("", timeout=15_000)
    expect(thread.get_by_text(lost, exact=True)).to_have_count(1)
    expect(page.locator("#relay-confirm")).to_be_hidden()
    assert inbox() == [first, second]
    assert len(posts) == 3, "A committed message must reconcile without another POST"

    # Changes after pressing send cancel the retry. Untouched drafts stay private too.
    offline(True)
    editor.fill("待补充")
    send.click()
    expect(status).to_contain_text("等待重连")
    edited = "等确认目录后再答复。"
    editor.fill(edited)
    expect(status).to_contain_text("已暂存")
    page.locator("#relay-next").click()
    unsent = "这条暂时不发。"
    editor.fill(unsent)
    expect(page.locator("#relay-network")).to_be_visible()
    with page.expect_response(lambda r: "/api/state" in r.url and r.ok, timeout=15_000):
        offline(False)
    expect(page.locator("#relay-network")).to_be_hidden()
    expect(editor).to_have_value(unsent)
    page.reload()
    expect(editor).to_have_value(unsent)
    page.locator("#relay-prev").click()
    expect(editor).to_have_value(edited)
    expect(status).to_contain_text("已暂存")
    assert inbox() == [first, second], "Reconnecting must not send edited or unsubmitted drafts"
    assert len(posts) == 4 and posts[-1]["text"] == "待补充"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", help="e.g. msedge or chrome")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        desk = Workspace(tmp)
        desk.init(relay.create("产品文案核对"), None)
        desk.update(relay.send, {"requestId": "batch-001", "items": [ISSUE]})
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        with ReviewServer(desk, port=0) as server:
            page = browser.new_page(
                locale="zh-CN", viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
            )
            page.set_default_timeout(7000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            worker = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            worker.start()
            try:
                exchange(page, server, args.screenshots)
                assert not errors, errors
            finally:
                page.context.close()
                server.shutdown()
                worker.join(5)
                browser.close()
    print(
        "PASS relay (390x844 and 320x640): draft, feedback, acknowledgement, result, acceptance, "
        "offline retry, lost response, unsent drafts"
    )


if __name__ == "__main__":
    main()
