"""Opt-in controls for one visible Windows Codex conversation.

Only the local server knows the binding marker and the native window. Nothing
from a phone is used as a driver command, a selector, a key or a coordinate.
"""

from __future__ import annotations

import re
import secrets
import threading
import time

from .desktop_driver import Driver, driver_path
from .errors import Conflict

_WRONG = "未识别到绑定的原会话。请在电脑上显示带本次绑定标记的聊天，再重新读取。"
_BLOCKED = "桌面控件不可用。请在电脑上检查权限弹窗或菜单，确认实际设置后再读取。"
_STALE = "桌面选择已变化或读取结果已过期，请重新读取后再选择。"
_MODEL = re.compile(r"GPT-[0-9][A-Za-z0-9. -]{0,55}")
_LEVEL = re.compile(r"第\s*(\d+)\s*项[，,]\s*共\s*(\d+)\s*项")
_CONTROL = threading.Lock()


def _one(items, message=_BLOCKED):
    rows = list(items)
    if len(rows) != 1:
        raise Conflict(message)
    return rows[0]


def _has_message(rows, marker):
    # A browser may expose a draft twice, as an Edit and as its Text child.
    by_index = {e["element_index"]: e for e in rows}
    for row in rows:
        if row["role"] != "Text" or not row.get("in_web_content") or marker not in row.get("label", ""):
            continue
        seen = set()
        while row and row["element_index"] not in seen:
            if row["role"] in ("Edit", "Button", "ListItem", "MenuItem", "ToolBar"):
                break
            seen.add(row["element_index"])
            row = by_index.get(row.get("parent_index"))
        if not row:
            return True
    return False


def _window(client):
    candidates = []
    for app in ("ChatGPT", "Codex"):
        result = client.call("list_windows", app=app, on_screen_only=True)
        for window in result.get("windows", []):
            if (
                window["app_name"].lower() == app.lower() + ".exe"
                and window["is_on_screen"]
                and not window["minimized"]
            ):
                candidates.append((window["pid"], window["window_id"]))
    return _one(candidates, "请在电脑上只保留一个可见的 Codex 主窗口，并显示绑定的原会话。")


class _Panel:
    """A short-lived driver connection. Recheck the chat after every input."""

    def __init__(self, client, window, marker):
        self.client = client
        self.target = {"pid": window[0], "window_id": window[1]}
        self.marker = marker
        self.caption = None
        self.started = time.monotonic()
        self.read()

    def read(self, *, pixels=False):
        d = self.client.call(
            "get_window_state",
            **self.target,
            include_screenshot=pixels,
            max_image_dimension=0,
            max_elements=3000,
            timeout_ms=5000,
            tree_format="elements",
            query=f"RootWebArea|{self.marker}|GPT-|选择模型|强度|Persistent|RadioButton|Dialog",
        )
        if not d.get("elements_complete") or any(d.get(k) != v for k, v in self.target.items()):
            raise Conflict(_BLOCKED)
        rows = d["elements"]
        if any(e["role"] == "Dialog" for e in rows) or len(rows) < 2:
            raise Conflict(_BLOCKED)
        # Only rendered message text counts. An unsent draft, window title,
        # sidebar button or a coincidentally identical project name does not.
        if not _has_message(rows, self.marker):
            raise Conflict(_WRONG)
        caption = _one(e for e in rows if e.get("automation_id") == "RootWebArea").get("label")
        if not caption or (self.caption and caption != self.caption):
            raise Conflict(_WRONG)
        self.caption = caption
        self.snapshot = d
        self.bounds = d["window_bounds"]
        self.button = _one(
            e
            for e in rows
            if e["role"] == "Button"
            and e.get("label", "").startswith("GPT-")
            and "expand" in e.get("actions", [])
            and e.get("enabled")
            and e["frame"]["y"] > self.bounds["y"] + self.bounds["height"] * 0.60
        )
        parts = self.button["label"].split("\xa0")
        if len(parts) != 2:
            raise Conflict(_BLOCKED)
        self.model, self.effort = (part.strip() for part in parts)
        if not _MODEL.fullmatch(self.model) or not re.fullmatch(r"[\w -]{1,24}", self.effort):
            raise Conflict(_BLOCKED)
        self.menu = [e for e in rows if e["element_index"] > self.button["element_index"]]

    def find(self, role, name):
        return [
            e for e in self.menu if e["role"] == role and e.get("label") == name and e.get("enabled")
        ]

    def press(self, element, *, fraction=None):
        f, b = element["frame"], self.bounds
        x, y = f["x"] - b["x"], f["y"] - b["y"]
        if not (0 <= x < x + f["w"] <= b["width"] and 0 <= y < y + f["h"] <= b["height"]):
            raise Conflict("目标控件在窗口外，请在电脑上调整窗口大小并重新读取。")
        if time.monotonic() - self.started > 16:
            raise Conflict("桌面响应较慢，已停止操作。请核对电脑上的选择并重新读取。")
        where = {"element_token": element["element_token"]}
        if fraction is not None:
            # This specific control is a custom slider without a UIA value setter.
            # Cua maps points in the same window capture, never screen coordinates.
            if f["w"] < 3 * f["h"] or not 0 < fraction < 1:
                raise Conflict(_BLOCKED)
            where = dict(
                **self.target,
                x=round(x + fraction * f["w"]),
                y=round(y + f["h"] / 2),
                coordinate_space={"width": b["width"], "height": b["height"]},
            )
        self.client.call(
            "click",
            scope="window",
            delivery_mode="background",
            ui_tree_revision=self.snapshot["ui_tree_revision"],
            **where,
        )
        time.sleep(0.30)
        self.read()

    def open(self):
        if self.find("MenuItem", "强度") or self.find("RadioButton", self.model):
            raise Conflict("电脑上已有模型菜单打开，请先关闭菜单再读取。")
        previous = self.model, self.effort
        self.press(self.button)
        if previous != (self.model, self.effort):
            raise Conflict(_STALE)
        return self.settings()

    def settings(self):
        slider = _one(self.find("MenuItem", "强度"))
        persistent = [e for e in self.menu if e["role"] == "CheckBox" and e.get("label") == "Persistent"]
        if persistent and _one(persistent).get("selected") is not False:
            raise Conflict("请先在电脑上确认 Persistent 模式。手机不会调整该开关。")
        statuses = [
            m
            for e in self.menu
            if e["role"] == "Text" and e.get("label", "").startswith(f"{self.model} {self.effort}")
            if (m := _LEVEL.search(e["label"]))
        ]
        level, count = map(int, _one(statuses).groups())
        levels = count - int(bool(persistent))
        if not 1 <= level <= levels <= 10:
            raise Conflict(_BLOCKED)
        return dict(model=self.model, effort=self.effort, level=level, levels=levels), slider

    def models(self):
        before = self.model, self.effort
        self.press(_one(self.find("MenuItem", "选择模型")))
        choices = {}
        for e in self.menu:
            if (
                e["role"] != "RadioButton"
                or not e.get("enabled")
                or not _MODEL.fullmatch(e.get("label", ""))
            ):
                continue
            if e["label"] in choices:
                raise Conflict(_BLOCKED)
            choices[e["label"]] = e
        if before != (self.model, self.effort) or not choices.get(self.model, {}).get("selected"):
            raise Conflict(_STALE)
        return choices

    def adjust(self, expected, level):
        self.read(pixels=True)
        current, slider = self.settings()
        if current != expected:
            raise Conflict(_STALE)
        f = slider["frame"]
        # The thumb centre ranges from half a thumb to width minus half a thumb.
        margin = f["h"] / (2 * f["w"])
        fraction = margin + (1 - 2 * margin) * (level - 1) / (current["levels"] - 1)
        self.press(slider, fraction=fraction)

    def close(self):
        # Do not dismiss any unrelated UI, notably permission prompts.
        submenu = bool(self.find("RadioButton", self.model))
        if not (self.find("MenuItem", "强度") or submenu):
            raise Conflict(_BLOCKED)
        expected = self.model, self.effort
        self.press(self.button)
        # Some versions dismiss one menu layer at a time.
        if submenu and self.find("MenuItem", "强度") and expected == (self.model, self.effort):
            self.press(self.button)
        if self.find("MenuItem", "强度") or self.find("RadioButton", self.model):
            raise Conflict("桌面菜单仍打开，请在电脑上核对设置后关闭菜单。")
        if expected != (self.model, self.effort):
            raise Conflict(_STALE)


class DesktopControls:
    def __init__(self, path, marker):
        self.path, self.marker = path, marker
        self.window = self.caption = self.last = None
        self.expiry = 0.0

    @classmethod
    def bind(cls):
        path = driver_path()
        marker = "InkProof-" + secrets.token_hex(10)
        print(f"仅在目标 Codex 原会话中展示本次绑定标记（不要放进手机消息）：{marker}", flush=True)
        return cls(path, marker)

    def handle(self, payload):
        if not _CONTROL.acquire(blocking=False):
            raise Conflict("桌面正在处理另一次操作，请稍后重新读取。")
        try:
            return self._handle(payload)
        except (KeyError, IndexError, TypeError, AttributeError, ArithmeticError, OSError):
            raise Conflict(_BLOCKED) from None
        finally:
            _CONTROL.release()

    def _handle(self, data):
        action = data.get("action") if isinstance(data, dict) else None
        if action == "inspect" and len(data) == 1:
            previous = None
        elif action in ("model", "effort") and set(data) == {
            "action",
            "revision",
            "model" if action == "model" else "level",
        }:
            previous = self.last
            if (
                not previous
                or data["revision"] != previous["revision"]
                or time.monotonic() > self.expiry
            ):
                raise Conflict(_STALE)
            if action == "model":
                if data["model"] not in previous["models"] or data["model"] == previous["model"]:
                    raise ValueError("请选择列表中的其他模型")
            elif (
                type(data["level"]) is not int
                or not 1 <= data["level"] <= previous["levels"]
                or data["level"] == previous["level"]
            ):
                raise ValueError("请选择范围内的其他推理强度")
        else:
            raise ValueError("桌面操作或字段无效")

        self.last = None  # Consume before any input, including on ambiguous failures.
        with Driver(self.path) as client:
            window = _window(client)
            if self.window and self.window != window:
                raise Conflict(_WRONG)
            panel = _Panel(client, window, self.marker)
            if self.caption and self.caption != panel.caption:
                raise Conflict(_WRONG)
            if previous and (previous["model"], previous["effort"]) != (panel.model, panel.effort):
                raise Conflict(_STALE)
            state, _ = panel.open()
            if previous and any(previous[k] != v for k, v in state.items()):
                panel.close()
                raise Conflict(_STALE)
            if action == "effort":
                panel.adjust(state, data["level"])
                models = previous["models"]
            else:
                choices = panel.models()
                models = list(choices)
                if action == "model":
                    if data["model"] not in choices:
                        panel.close()
                        raise Conflict(_STALE)
                    panel.press(choices[data["model"]])
            if previous:
                state, _ = panel.settings()
            panel.close()
            if action == "model" and state["model"] != data["model"]:
                raise Conflict("桌面未确认新模型，请检查可用模型和权限后重新读取。")
            if action == "effort" and (
                state["level"] != data["level"]
                or state["model"] != previous["model"]
                or state["effort"] == previous["effort"]
            ):
                raise Conflict("桌面强度与请求不符，请核对后重新读取。")
            self.window, self.caption = window, panel.caption
            self.last = dict(**state, models=models, revision=secrets.token_urlsafe(18))
            self.expiry = time.monotonic() + 300
            return self.last
