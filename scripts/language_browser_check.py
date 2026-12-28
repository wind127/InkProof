"""Language detection, switching and output preferences on the real review server."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from inkproof import engine, relay
from inkproof.server import ReviewServer
from inkproof.store import Workspace


def settings(page, ui, output=None):
    page.locator("#language-button").click()
    page.locator("#ui-language").select_option(ui)
    if output is not None:
        page.locator("#review-language").select_option(output)
    page.locator("#language-save").click()
    expect(page.locator("#language-dialog")).to_be_hidden()


def check_width(page, *selectors):
    for width in (320, 380, 381, 390, 480, 481, 640, 641, 840, 841, 960, 961, 1080, 1081, 1280):
        page.set_viewport_size({"width": width, "height": 750})
        for name in ("html", "#masthead", *selectors):
            assert page.locator(name).evaluate("el => el.scrollWidth <= el.clientWidth + 1"), (
                name,
                width,
            )
        # The page can fit while the toolbar squeezes a short filename to zero width.
        if width > 640:
            assert page.locator("#document span").evaluate(
                "el => el.clientWidth > 0 && el.scrollWidth <= el.clientWidth + 1"
            ), ("filename", width)
        assert page.locator(".brand span").evaluate(
            """el => el.getBoundingClientRect().right <=
                document.querySelector('.toolbar').getBoundingClientRect().left"""
        ), ("brand overlaps toolbar", width)
    page.set_viewport_size({"width": 390, "height": 844})


def capture(page, folder, name):
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        expect(page.locator("#toast")).to_be_empty()
        page.screenshot(path=folder / f"{name}.png", animations="disabled")


def messages(page, server, shots):
    page.goto(server.link())
    expect(page.locator("#relay-send")).to_have_text("Send")
    check_width(page, "#relay-editor", "#relay-thread")
    text = "保留中文原文 <em>and punctuation</em>"
    editor = page.locator("#relay-text")
    editor.fill(text)
    expect(page.locator("#relay-context blockquote")).to_be_visible()
    capture(page, shots, "relay-en")
    settings(page, "zh-CN", "en")
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    expect(page.locator("#relay-context blockquote")).to_be_visible()
    expect(page.locator("#relay-send")).to_have_text("发送")
    expect(editor).to_have_value(text)
    page.reload()
    expect(editor).to_have_value(text)
    expect(page.locator("#relay-title")).to_have_text("Keep the original title")
    page.locator("#language-button").click()
    expect(page.locator("#review-language")).to_have_value("en")
    capture(page, shots, "language-zh")
    page.locator("#ui-language").select_option("auto")
    page.locator("#language-cancel").click()
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    with page.expect_response("**/api/action") as sent:
        page.locator("#relay-send").click()
    assert sent.value.ok
    (reply,) = relay.inbox(server.workspace.read()[0])["messages"]
    assert reply["text"] == text and reply["reviewLanguage"] == "en"
    settings(page, "auto", "interface")
    expect(page.locator("#relay-send")).to_have_text("Send")
    expect(page.locator("#relay-log em")).to_have_count(0)
    expect(page.locator("#relay-log")).to_contain_text(text)
    assert server.workspace.read()[0]["version"] == 2


def document(page, server, shots):
    prompts = []

    def respond(prompt, schema):
        prompts.append(prompt)
        if "reviews" in schema["properties"]:
            return {
                "reviews": [
                    {
                        "block": "L1",
                        "before": "从 72 分升至 78 分",
                        "title": "Report the score difference",
                        "severity": "major",
                        "reason": "The change is measured in points.",
                        "suggestion": "Include the six-point increase.",
                    }
                ]
            }
        return {
            "changes": [
                {"id": "R1", "after": "从 72 分升至 78 分，提高了 6 分", "comment": "补充分差。"}
            ],
            "skipped": [],
        }

    server.jobs.runner = respond
    page.goto(server.link())
    expect(page.locator("#reading h1")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
    settings(page, "en", "interface")
    check_width(page, "#scroll", "#controls")
    page.locator("#language-button").click()
    capture(page, shots, "language-en")
    page.locator("#language-close").click()

    def action(name):
        page.locator(f'[data-action="{name}"]:visible').first.click()

    action("codex")
    expect(page.locator("#sheet")).to_contain_text("English")
    action("manual")
    prompt = page.locator("#prompt").input_value()
    assert "in English" in prompt and "--round " in prompt and "original language" in prompt
    action("close")
    assert not prompts
    action("codex")
    action("run-codex")
    expect(page.locator("#reading h1")).to_have_text("Report the score difference", timeout=12000)
    assert "评语和说明使用英文" in prompts[0]
    expect(page.locator("#reading")).to_contain_text("从 72 分升至 78 分")
    check_width(page, "#scroll", "#controls")
    capture(page, shots, "review-en")
    action("agree")
    settings(page, "en", "zh-CN")
    action("codex")
    expect(page.locator("#sheet")).to_contain_text("Simplified Chinese")
    action("run-codex")
    expect(page.locator("#reading")).to_contain_text("补充分差。", timeout=12000)
    assert len(prompts) == 2 and "评语和说明使用简体中文" in prompts[-1]
    check_width(page, "#scroll", "#controls")
    capture(page, shots, "revision-en")
    action("records")
    expect(page.locator("#sheet .timeline")).to_contain_text("Draft submitted")


def login(browser, server):
    with browser.new_context(locale="fr-FR") as context:
        page = context.new_page()
        page.add_init_script("Object.defineProperty(window, 'localStorage', {get(){throw Error()}})")
        page.goto(server.link().split("#")[0])
        expect(page.locator("#login h1")).to_have_text("Open review")
        page.locator("#token").fill("invalid")
        settings(page, "zh-CN")
        expect(page.locator("#token")).to_have_value("invalid")
        expect(page.locator("#login h1")).to_have_text("打开评审")
        settings(page, "auto")
        page.locator("#login button").click()
        expect(page.locator("#login [role=alert]")).to_contain_text("access code")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        for flow, locale in [(messages, "en-GB"), (document, "zh-TW")]:
            desk = Workspace(Path(tmp) / flow.__name__)
            if flow is messages:
                desk.init(relay.create("Results"), None)
                item = {
                    "id": "R1",
                    "title": "Keep the original title",
                    "text": "Check the score difference.",
                    "context": "从 72 分升至 78 分",
                    "location": "Results",
                }
                desk.update(relay.send, {"requestId": "test", "items": [item]})
            else:
                data = "平均分从 72 分升至 78 分。".encode()
                desk.init(engine.create("Results.md", data, []), data)
            with ReviewServer(desk, port=0, codex=flow is document) as server:
                worker = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
                worker.start()
                page = browser.new_page(locale=locale, viewport={"width": 390, "height": 844})
                page.set_default_timeout(8000)
                errors = []
                page.on("pageerror", lambda error, log=errors: log.append(str(error)))
                try:
                    if flow is messages:
                        login(browser, server)
                    flow(page, server, args.screenshots)
                    assert not errors, errors
                finally:
                    page.context.close()
                    server.shutdown()
                    worker.join(5)
        browser.close()
    print("PASS language detection, overrides, storage fallback, relay, prompts and direct review")


if __name__ == "__main__":
    main()
