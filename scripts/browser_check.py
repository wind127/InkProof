"""Run the real app in disposable workspaces. Pass --channel msedge to use an installed Edge."""

from __future__ import annotations

import argparse
import re
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from playwright.sync_api import expect, sync_playwright

from inkproof import engine
from inkproof.demo import TEXT, demo
from inkproof.server import ReviewServer
from inkproof.store import Workspace
from inkproof.tls import local_certificate


def button(page, action):
    return page.locator(f'button[data-action="{action}"]:visible').first


def loaded(page):
    expect(page.locator("#reading h1")).to_be_visible()
    expect(page.locator("body")).not_to_have_attribute("aria-busy", "true")
    assert "#" not in page.url
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("#scroll").evaluate("el=>el.scrollWidth<=el.clientWidth+1")


def press(page, action):
    button(page, action).click()
    expect(page.locator("body")).not_to_have_attribute("aria-busy", "true")


def capture(page, screenshots, name):
    loaded(page)
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=screenshots / (name + ".png"), animations="disabled")


def check_history(page, server, item_id=None):
    """Compare the displayed timeline with the saved edits, including same-version batches."""
    press(page, "item-history" if item_id else "records")
    timeline = page.locator("#sheet .timeline")
    expect(timeline).to_be_visible()
    expect(timeline).to_contain_text("提交试改")
    state, _ = server.workspace.read()
    versions = [
        row["version"] for row in reversed(state["history"]) if item_id is None or row["id"] == item_id
    ]
    shown = [int(v) for v in re.findall(r"(?:[vV]|版本)\s*(\d+)", timeline.inner_text())]
    assert shown == versions, (shown, versions)
    return timeline


def demo_flow(page, server, screenshots, device):
    page.goto(server.link())
    capture(page, screenshots, device + "-review")
    for a in ("agree", "custom", "reject", "later"):
        expect(button(page, a)).to_be_in_viewport()
    press(page, "context")
    expect(page.locator("blockquote")).to_contain_text("表 4-2")
    press(page, "custom")
    press(page, "save")
    expect(page.locator("#error")).to_contain_text("要求")
    note = "只删“显著”，保留两个数值，不补写检验结果。"
    page.locator("#input").fill(note)
    press(page, "save")
    press(page, "agree")
    press(page, "undo")
    expect(page.locator("#reading h1")).to_contain_text("因果")
    press(page, "agree")
    press(page, "reject")
    press(page, "later")
    loaded(page)
    press(page, "simulate")
    if screenshots:
        expect(page.locator("#toast")).to_have_text("", timeout=5000)
    capture(page, screenshots, device + "-diff")
    expect(page.locator("#reading")).to_contain_text(note)
    expect(page.locator("blockquote del")).to_have_text("显著")
    expect(page.locator(".legend")).to_have_text("删除 2 字")
    timeline = check_history(page, server, "R1")
    expect(timeline).to_contain_text(note)
    expect(timeline).not_to_contain_text("因果")
    press(page, "close")
    page.locator('[data-view="after"]').click()
    expect(page.locator("blockquote")).not_to_contain_text("显著")
    page.locator('[data-view="diff"]').click()
    press(page, "accept")
    expect(page.locator("#reading")).to_contain_text("已同意的建议")
    expect(page.locator("#reading")).not_to_contain_text("我的要求")
    press(page, "return")
    page.locator("#input").fill("再压缩一句")
    press(page, "save")
    expect(page.locator("#reading h1")).to_contain_text("计划外")
    press(page, "dismiss")
    page.reload()
    loaded(page)
    timeline = check_history(page, server)
    expect(timeline).to_contain_text(note)
    expect(timeline).to_contain_text("再压缩一句")
    if device == "phone":
        capture(page, screenshots, "phone-history")
    press(page, "close")
    press(page, "export")
    with page.expect_download() as download:
        press(page, "download")
    assert download.value.path().read_bytes() == TEXT.replace("显著提升", "提升").encode()
    press(page, "export")
    with page.expect_download() as report:
        press(page, "report")
    assert "再压缩一句" in report.value.path().read_text(encoding="utf-8")
    if device == "phone":
        press(page, "queue")
        page.locator('#sheet [data-pick="status"]').select_option("later")
        expect(page.locator('#sheet [data-id="R4"]')).to_be_visible()
        page.locator('#sheet [data-id="R4"]').click()
        expect(page.locator("#reading h1")).to_contain_text("配置")
        loaded(page)


def edit_note_flow(page, server, screenshots, device):
    """Editing a saved condition should not reset it or write a version on cancel."""
    page.goto(server.link())
    loaded(page)
    initial = "删掉“显著”。"
    updated = "只删掉“显著”，两个数值都保留。"
    press(page, "custom")
    page.locator("#input").fill(initial)
    press(page, "save")
    expect(page.locator("#sheet")).not_to_be_visible()
    saved, _ = server.workspace.read()
    assert saved["items"][0]["note"] == initial

    def reopen():
        press(page, "queue")
        search = page.locator("#sheet input[type=search]")
        search.fill("没有对应的意见")
        expect(page.locator("#sheet .no-match")).to_be_visible()
        search.fill("显著")
        expect(page.locator("#sheet .queue-item:visible")).to_have_count(1)
        search.fill("")
        expect(page.locator("#sheet .queue-item:visible")).to_have_count(4)
        page.locator('#sheet [data-id="R1"]').click()
        expect(page.locator("#sheet")).not_to_be_visible()
        loaded(page)
        press(page, "edit-note")

    reopen()
    expect(page.locator("#input")).to_have_value(initial)
    page.locator("#input").fill(updated)
    press(page, "save")
    expect(page.locator("#sheet")).not_to_be_visible()
    edited, _ = server.workspace.read()
    assert edited["version"] == saved["version"] + 1
    assert edited["items"][0]["decision"] == "custom" and edited["items"][0]["note"] == updated

    reopen()
    expect(page.locator("#input")).to_have_value(updated)
    page.locator("#input").fill("未提交的改动")
    press(page, "close")
    expect(page.locator("#sheet")).not_to_be_visible()
    expect(page.locator("#reading")).to_contain_text(updated)
    cancelled, _ = server.workspace.read()
    assert cancelled["version"] == edited["version"]
    assert cancelled["items"][0]["note"] == updated
    press(page, "queue")
    page.locator("#sheet input[type=search]").fill("两个数值")
    expect(page.locator("#sheet .queue-item:visible")).to_have_count(1)
    press(page, "close")
    page.locator('#controls [data-key="pending"]').click()
    expect(page.locator("#reading h1")).to_contain_text("因果")
    press(page, "records")
    page.locator("#sheet .jump").first.click()
    expect(page.locator("#reading")).to_contain_text(updated)


def live_flow(page, server, screenshots, device):
    # This path uses independent, out-of-browser AI exchange writes, never the demo transition.
    desk = server.workspace
    page.goto(server.link())
    loaded(page)
    press(page, "codex")
    expect(page.locator("#prompt")).to_have_value(re.compile(".*context --full.*"))
    press(page, "close")
    text = "结果提升。"
    row = dict(
        id="R1", block="L1", before=text, title="质量 <检测>", reason="看结果", suggestion="补充范围"
    )
    s = desk.update(engine.add_reviews, {"version": 1, "reviews": [row]})
    press(page, "refresh")
    expect(page.locator("#reading h1")).to_have_text(row["title"])
    press(page, "agree")
    state, data = desk.read()
    task = engine.context(state, data)["tasks"][0]
    assert state["version"] == s["version"] + 1
    desk.update(
        engine.propose, {"version": state["version"], "changes": [task | {"after": "本文结果提升。"}]}
    )
    press(page, "refresh")
    expect(page.locator("blockquote ins")).to_have_text("本文")
    press(page, "accept")
    press(page, "export")
    with page.expect_download() as download:
        press(page, "download")
    assert download.value.path().read_bytes() == "本文结果提升。".encode()


def direct_flow(page, server, screenshots, device):
    """Use the real local bridge and browser polling, substituting only the model."""
    gate = Event()
    calls = []

    def respond(prompt, schema):
        calls.append(prompt)
        if "reviews" in schema["properties"]:
            return {
                "reviews": [
                    {
                        "block": "L1",
                        "before": "结果提升。",
                        "severity": "major",
                        "title": "研究范围是否明确？",
                        "reason": "范围不明确",
                        "suggestion": "限定为本次实验。",
                    }
                ]
            }
        if not gate.wait(30):
            raise RuntimeError("test did not release the job")
        return {
            "changes": [{"id": "R1", "after": "本次实验结果提升。", "comment": "限定适用范围。"}],
            "skipped": [],
        }

    server.jobs.runner = respond
    page.goto(server.link())
    capture(page, screenshots, "direct-start")
    press(page, "codex")
    expect(page.locator("#sheet")).to_contain_text("全文")
    press(page, "close")
    assert not calls
    press(page, "codex")
    press(page, "run-codex")
    expect(page.locator("#reading h1")).to_have_text("研究范围是否明确？", timeout=10000)
    press(page, "custom")
    page.locator("#input").fill("只加“本次实验”")
    press(page, "save")
    press(page, "codex")
    expect(page.locator("#sheet")).to_contain_text("1 条待试改")
    capture(page, screenshots, device + "-confirm")
    # A second authorized browser can watch phone tasks without starting any.
    desktop = page.context.browser.new_page(locale="zh-CN", viewport={"width": 1280, "height": 800})
    desktop.goto(server.link())
    loaded(desktop)
    press(desktop, "records")
    press(desktop, "tasks")
    expect(desktop.locator("#activities")).to_contain_text("评审")
    try:
        press(page, "run-codex")
        expect(page.locator("#job-status")).to_contain_text("正在试改")
        page.reload()
        loaded(page)
        expect(page.locator("#job-status")).to_contain_text("正在试改")
        expect(button(page, "accept")).not_to_be_visible()
        expect(desktop.locator("#activities")).to_contain_text("正在试改", timeout=10000)
    finally:
        gate.set()
    expect(page.locator("blockquote ins")).to_have_text("本次实验", timeout=10000)
    expect(desktop.locator("#activities .result")).to_have_count(2, timeout=10000)
    capture(desktop, screenshots, "desktop-tasks")
    press(desktop, "close")
    press(desktop, "records")
    expect(desktop.locator("#sheet")).to_contain_text("刷新")
    press(desktop, "tasks")
    expect(desktop.locator("#activities .result")).to_have_count(2)
    desktop.close()
    assert len(calls) == 2 and "只加“本次实验”" in calls[-1]
    capture(page, screenshots, "direct-result")
    press(page, "accept")
    timeline = check_history(page, server)
    expect(timeline).to_contain_text("只加“本次实验”")
    press(page, "tasks")
    tasks = page.locator("#sheet")
    expect(tasks).to_contain_text("评审")
    expect(tasks).to_contain_text("试改")
    expect(tasks).to_contain_text(re.compile("已完成.*已完成", re.S))
    press(page, "close")
    press(page, "export")
    with page.expect_download() as download:
        press(page, "download")
    assert download.value.path().read_bytes() == "本次实验结果提升。".encode()


def history_flow(page, server, screenshots, device):
    """Check pagination and disclose work beyond the current chapter before sending."""
    desk = server.workspace
    calls = []
    server.jobs.runner = lambda *args: calls.append(args)
    reviews = [
        dict(
            id="R1",
            block="L1",
            before="结果",
            section="结果分析",
            title="范围",
            reason="过宽",
            suggestion="限定范围",
        ),
        dict(
            id="R2",
            block="L1",
            before="提升",
            section="讨论",
            title="幅度",
            reason="无数据",
            suggestion="补说明",
        ),
    ]
    state = desk.update(engine.add_reviews, {"version": 1, "reviews": reviews})
    for index in range(32):
        state = desk.update(
            engine.act,
            dict(
                action="decide",
                version=state["version"],
                id="R1",
                decision="custom",
                note=f"要求 {index}",
            ),
        )
    state = desk.update(
        engine.act,
        dict(action="decide", version=state["version"], id="R2", decision="agree"),
    )
    page.goto(server.link())
    loaded(page)
    press(page, "records")
    expect(page.locator(".timeline li")).to_have_count(30)
    press(page, "more-records")
    expect(page.locator(".timeline li")).to_have_count(len(state["history"]))
    expect(button(page, "more-records")).not_to_be_visible()
    press(page, "close")
    press(page, "queue")
    page.locator('#sheet [data-pick="chapter"]').select_option("结果分析")
    page.locator('#sheet [data-id="R1"]').click()
    loaded(page)
    press(page, "codex")
    expect(page.locator(".outside")).to_contain_text("1 条在当前筛选范围外")
    expect(page.locator(".job-list li:visible")).to_have_count(2)
    expect(page.locator(".job-list")).to_contain_text("要求 31")
    expect(page.locator(".job-list")).to_contain_text("讨论")
    press(page, "close")
    assert not calls and desk.read()[0]["version"] == state["version"]


def pairing_flow(browser, root):
    """Exercise the real TLS server with two independent, disposable cookie jars."""
    desk = Workspace(root)
    desk.init(*demo())
    cert, key, _ = local_certificate(desk.root, "127.0.0.1")
    errors = []
    with ExitStack() as stack:
        server = stack.enter_context(ReviewServer(desk, port=0, tls=(cert, key)))
        worker = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        stack.callback(worker.join, 5)
        stack.callback(server.shutdown)

        # Only these two loopback test contexts accept the ephemeral certificate.
        def phone():
            context = browser.new_context(
                locale="zh-CN",
                ignore_https_errors=True,
                viewport={"width": 390, "height": 844},
                has_touch=True,
            )
            stack.callback(context.close)
            context.set_default_timeout(6000)
            context.on("weberror", lambda event: errors.append(str(event.error)))
            return context

        first, second = phone(), phone()
        home = server.link()
        invite = home + "pair/" + server.pairing.issue()
        page = first.new_page()
        page.goto(home)
        expect(page.locator("#pair-help")).to_be_visible()
        expect(page.locator("#token, #reading h1")).to_have_count(0)
        assert first.request.get(home + "api/state").status == 401

        page.goto(invite)
        expect(page.locator("#pair-submit")).to_be_in_viewport()
        expect(page.locator("#pair-form")).to_contain_text("90 天")
        assert not server.pairing.devices() and not first.cookies(home)
        page.locator("#device-label").fill("测试手机")
        page.locator("#pair-submit").click()
        loaded(page)
        assert page.url == home
        (device,) = server.pairing.devices()
        (cookie,) = first.cookies(home)
        assert device["label"] == "测试手机"
        assert device["expires"] - device["created"] == 90 * 24 * 3600
        assert abs(cookie["expires"] - device["expires"]) < 10
        assert cookie["name"] == server.cookie and cookie["path"] == "/"
        assert cookie["secure"] and cookie["httpOnly"]
        assert not page.evaluate("document.cookie || sessionStorage.getItem('inkproof.token')")
        page.close()

        # A new tab has no original fragment or tab-scoped storage.
        page = first.new_page()
        page.goto(home)
        loaded(page)
        expect(page.locator("#reading h1")).to_contain_text("显著提升")
        other = second.new_page()
        other.goto(invite)
        with other.expect_response(home + "api/pair") as replay:
            other.locator("#pair-submit").click()
        assert replay.value.status == 401
        expect(other.locator("#pair-help")).to_contain_text("重新扫码")
        assert other.url == home and not second.cookies(home)
        assert second.request.get(home + "api/state").status == 401

        # Scanning a new invitation while paired must leave it available.
        fresh = home + "pair/" + server.pairing.issue()
        page.goto(fresh)
        loaded(page)
        assert page.url == home and server.pairing.devices() == [device]
        other.goto(fresh)
        other.locator("#pair-submit").click()
        loaded(other)

        # An offline phone keeps the draft, including through a successful
        # background session check. Revocation clears even an open editor.
        page.bring_to_front()
        press(page, "custom")
        draft = "只删显著，保留具体数值"
        page.locator("#input").fill(draft)
        first.set_offline(True)
        page.evaluate("window.dispatchEvent(new Event('pageshow'))")
        expect(page.locator("#toast")).to_contain_text("恢复网络")
        expect(page.locator("#input")).to_have_value(draft)
        with page.expect_response(home + "api/session") as resumed:
            first.set_offline(False)
            page.evaluate("window.dispatchEvent(new Event('pageshow'))")
        assert resumed.value.json()["authenticated"] is True
        expect(page.locator("#input")).to_have_value(draft)
        assert server.pairing.revoke(device["id"])
        page.evaluate("window.dispatchEvent(new Event('pageshow'))")
        expect(page.locator("#pair-help")).to_contain_text("重新扫码")
        expect(page.locator("#token, #reading h1, #input")).to_have_count(0)
        assert first.request.get(home + "api/state").status == 401
        other.reload()
        loaded(other)
        assert not errors, errors
        print("PASS pairing (HTTPS, 390x844)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", help="e.g. msedge or chrome")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, channel=args.channel)
        source = Path(tmp) / "test.md"
        source.write_bytes("结果提升。".encode())
        for name, width, height, flow in [
            ("desktop", 1366, 850, demo_flow),
            ("phone", 390, 844, demo_flow),
            ("small", 320, 640, demo_flow),
            ("live", 375, 700, live_flow),
            ("direct", 360, 740, direct_flow),
            ("edit-note", 390, 844, edit_note_flow),
            ("history", 360, 740, history_flow),
        ]:
            desk = Workspace(Path(tmp) / name)
            if flow in (demo_flow, edit_note_flow):
                desk.init(*demo())
            else:
                data = source.read_bytes()
                desk.init(engine.create(source.name, data, []), data, source)
            with ReviewServer(desk, port=0, codex=flow in (direct_flow, history_flow)) as server:
                worker = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
                worker.start()
                page = browser.new_page(
                    locale="zh-CN", viewport={"width": width, "height": height}, has_touch=width < 800
                )
                page.set_default_timeout(6000)
                errors = []
                page.on("pageerror", lambda error, log=errors: log.append(str(error)))
                try:
                    flow(page, server, args.screenshots, name)
                    assert not errors, errors
                    print(f"PASS {name} ({width}x{height})")
                finally:
                    page.context.close()
                    server.shutdown()
                    worker.join(5)
        pairing_flow(browser, Path(tmp) / "pairing")
        browser.close()


if __name__ == "__main__":
    main()
