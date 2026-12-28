"""Exercise phone controls with a real relay page and a simulated Codex desktop."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from inkproof import relay
from inkproof.server import ReviewServer
from inkproof.store import Workspace


def exercise(page, server, screenshot):
    requests = []
    button = page.locator("#relay-desktop")
    dialog = page.get_by_role("dialog", name="Codex 模型与推理强度")
    editor = page.locator("#relay-text")
    page.goto(server.link())
    expect(editor).to_be_visible()
    expect(button).to_have_count(0)
    draft = "请保留原有数据。"
    editor.fill(draft)

    def enable(route):
        response = route.fetch()
        route.fulfill(json=response.json() | {"desktopControls": True})

    page.route("**/api/state", enable)
    page.route("**/api/desktop", lambda route: requests.append(route))
    page.reload()
    expect(editor).to_have_value(draft)
    expect(button).to_be_visible()
    button.click()
    expect(dialog).to_be_visible()
    assert not requests
    inspect = dialog.get_by_role("button", name="读取设置")
    model = dialog.get_by_label("模型", exact=True)
    level = dialog.get_by_label("推理强度")
    switch = dialog.get_by_role("button", name="切换模型")
    adjust = dialog.get_by_role("button", name="调整强度")
    status = dialog.get_by_role("status")
    round_id = server.workspace.read()[0]["round"]

    def submit(control, action, **fields):
        before = len(requests)
        with page.expect_request("**/api/desktop") as sent:
            control.click()
        assert sent.value.method == "POST"
        assert sent.value.post_data_json == {"round": round_id, "action": action, **fields}
        expect(inspect).to_be_disabled()
        assert len(requests) == before + 1
        return requests[-1]

    data = {
        "model": "GPT-6.3 Astra",
        "models": ["GPT-6.3 Astra", "GPT-6.2 Astra"],
        "effort": "Max",
        "level": 5,
        "levels": 6,
        "revision": "r1",
    }
    submit(inspect, "inspect").fulfill(json=data)
    expect(status).to_contain_text("Max")
    expect(model).to_have_value(data["model"])
    expect(level).to_have_value("5")
    expect(switch).to_be_disabled()
    expect(adjust).to_be_disabled()
    for width in (320, 390):
        page.set_viewport_size({"width": width, "height": 720})
        for selector in ("#masthead", "#relay-settings", "#relay-options"):
            assert page.locator(selector).evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    if screenshot:
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=screenshot, animations="disabled")

    level.select_option("3")
    model.select_option("GPT-6.2 Astra")
    expect(level).to_have_value("5")
    expect(adjust).to_be_disabled()
    route = submit(switch, "model", revision="r1", model="GPT-6.2 Astra")
    expect(switch).to_be_disabled()
    expect(level).to_be_disabled()
    dialog.get_by_role("button", name="关闭设置").click()
    button.click()
    expect(inspect).to_be_disabled()
    data.update(model="GPT-6.2 Astra", levels=5, revision="r2")
    route.fulfill(json=data)
    expect(status).to_contain_text(data["model"])
    expect(level.locator("option")).to_have_count(5)
    level.select_option("4")
    data.update(level=4, effort="High", revision="r3")
    submit(adjust, "effort", revision="r2", level=4).fulfill(json=data)
    expect(status).to_contain_text("High")

    level.select_option("3")
    submit(adjust, "effort", revision="r3", level=3).fulfill(
        status=409, json={"error": "请在电脑上处理权限提示。"}
    )
    expect(status).to_contain_text("权限提示")
    expect(adjust).to_be_hidden()
    submit(inspect, "inspect").fulfill(json=data)
    model.select_option("GPT-6.3 Astra")
    submit(switch, "model", revision="r3", model="GPT-6.3 Astra").abort()
    expect(status).to_contain_text("重新读取")
    expect(switch).to_be_hidden()
    page.keyboard.press("Escape")
    with page.expect_response(lambda res: "/api/state" in res.url):
        page.evaluate("window.dispatchEvent(new Event('online'))")
    expect(editor).to_have_value(draft)
    assert len(requests) == 6, "A lost desktop response must not trigger another settings request"
    assert not relay.inbox(server.workspace.read()[0])["messages"]
    button.click()
    submit(inspect, "inspect").fulfill(status=401, json={"error": "已撤销授权"})
    expect(page.locator("#login")).to_be_visible()
    expect(button).to_have_count(0)
    expect(dialog).to_have_count(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel")
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        desk = Workspace(tmp)
        desk.init(relay.create("论文核对"), None)
        item = {"id": "R1", "title": "核对实验数据", "text": "请确认第二组数据。"}
        desk.update(relay.send, {"requestId": "batch-001", "items": [item]})
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        with ReviewServer(desk, port=0) as server:
            page = browser.new_page(
                locale="zh-CN", viewport={"width": 390, "height": 720}, has_touch=True, is_mobile=True
            )
            page.set_default_timeout(7000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            worker = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            worker.start()
            try:
                exercise(page, server, args.screenshot)
                assert not errors, errors
            finally:
                page.context.close()
                server.shutdown()
                worker.join(5)
                browser.close()
    print("PASS desktop controls (320px, 390px), drafts, stale state, lost response and revocation")


if __name__ == "__main__":
    main()
