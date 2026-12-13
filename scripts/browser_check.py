"""Run the real app in disposable workspaces. Pass --channel msedge to use an installed Edge."""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from playwright.sync_api import expect, sync_playwright

from inkproof import engine
from inkproof.demo import TEXT, demo
from inkproof.server import ReviewServer
from inkproof.store import Workspace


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
    page.locator('[data-view="after"]').click()
    expect(page.locator("blockquote")).not_to_contain_text("显著")
    page.locator('[data-view="diff"]').click()
    press(page, "accept")
    press(page, "return")
    page.locator("#input").fill("再压缩一句")
    press(page, "save")
    expect(page.locator("#reading h1")).to_contain_text("计划外")
    press(page, "dismiss")
    page.reload()
    loaded(page)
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
        if not gate.wait(15):
            raise RuntimeError("test did not release the job")
        return {
            "changes": [{"id": "R1", "after": "本次实验结果提升。", "comment": "限定适用范围。"}],
            "skipped": [],
        }

    server.jobs.runner = respond
    page.goto(server.link())
    loaded(page)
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
    try:
        press(page, "run-codex")
        expect(page.locator("#job-status")).to_contain_text("正在试改")
        page.reload()
        loaded(page)
        expect(page.locator("#job-status")).to_contain_text("正在试改")
        expect(button(page, "accept")).not_to_be_visible()
    finally:
        gate.set()
    expect(page.locator("blockquote ins")).to_have_text("本次实验", timeout=10000)
    assert len(calls) == 2 and "只加“本次实验”" in calls[-1]
    press(page, "accept")
    press(page, "export")
    with page.expect_download() as download:
        press(page, "download")
    assert download.value.path().read_bytes() == "本次实验结果提升。".encode()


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
        ]:
            desk = Workspace(Path(tmp) / name)
            if flow is demo_flow:
                desk.init(*demo())
            else:
                data = source.read_bytes()
                desk.init(engine.create(source.name, data, []), data, source)
            with ReviewServer(desk, port=0, codex=flow is direct_flow) as server:
                worker = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
                worker.start()
                page = browser.new_page(
                    viewport={"width": width, "height": height}, has_touch=width < 800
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
        browser.close()


if __name__ == "__main__":
    main()
