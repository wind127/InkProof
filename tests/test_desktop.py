"""Exercise the controller with synthetic window snapshots and no OS input."""

import json

import pytest

from inkproof import desktop
from inkproof.errors import Conflict

MARK = "InkProof-test-binding"
A, B = "GPT-6 Example", "GPT-5.5 Example"


class Window:
    def __init__(self):
        self.page = "closed"
        self.model = A
        self.level = 3
        self.marker = MARK
        self.caption = "Same chat title"
        self.hwnd = 71
        self.generation = 0
        self.inputs = []
        self.complete = True
        self.ignore = self.modal = self.switch = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def snapshot(self):
        self.generation += 1
        rows = []

        def add(role, label, **extra):
            i = len(rows)
            rows.append(
                dict(
                    role=role,
                    label=label,
                    element_index=i,
                    in_web_content=True,
                    enabled=True,
                    element_token=f"s{self.generation:08x}:{i}",
                    frame={"x": 800, "y": 300, "w": 220, "h": 30},
                    **extra,
                )
            )

        add("Document", self.caption, automation_id="RootWebArea")
        add("Button", MARK)
        add("Edit", MARK)
        add("Text", "only in original chat: " + self.marker)
        effort = ("Low", "Medium", "High")[self.level - 1]
        add("Button", self.model + " \xa0 " + effort, actions=["expand"])
        rows[-1]["frame"]["y"] = 750
        if self.page == "settings":
            add("MenuItem", "选择模型")
            add("MenuItem", "强度")
            add("CheckBox", "Persistent", selected=False)
            add("Text", f"{self.model} {effort}，第 {self.level} 项，共 4 项。")
        if self.page == "choices":
            for name in (A, B):
                add("RadioButton", name, selected=name == self.model)
        if self.page == "prompt":
            add("Dialog", "请确认权限")
            add("Button", "继续")
        self.rows = rows
        return dict(
            pid=81,
            window_id=self.hwnd,
            ui_tree_revision=self.generation,
            window_bounds=dict(x=100, y=20, width=1100, height=800),
            elements_complete=self.complete,
            elements=rows,
        )

    def call(self, method, **kw):
        if method == "list_windows":
            item = dict(
                app_name="ChatGPT.exe", pid=81, window_id=self.hwnd, minimized=False, is_on_screen=True
            )
            return {"windows": [item] if kw["app"] == "ChatGPT" else []}
        if method == "get_window_state":
            self.pixels = kw["include_screenshot"]
            return self.snapshot()
        assert method == "click"
        assert kw["scope"] == "window" and kw["delivery_mode"] == "background"
        assert kw["ui_tree_revision"] == self.generation
        if "element_token" in kw:
            elem = next(e for e in self.rows if e["element_token"] == kw["element_token"])
            self.inputs.append(elem["label"])
            if elem["role"] == "Button" and "expand" in elem.get("actions", []):
                self.page = "settings" if self.page == "closed" else "closed"
            elif elem["role"] == "RadioButton":
                if not self.ignore:
                    self.model = elem["label"]
                self.page = "settings"
            else:
                assert elem["label"] == "选择模型"
                self.page = "choices"
        else:
            assert self.pixels and kw["pid"] == 81 and kw["window_id"] == self.hwnd
            assert kw["y"] == 295 and kw["coordinate_space"] == {"width": 1100, "height": 800}
            self.inputs.append("强度")
            if not self.ignore:
                self.level = {715: 1, 810: 2, 905: 3}[kw["x"]]
            if self.modal:
                self.page = "prompt"
        if self.switch:
            self.marker = "different-chat"
        return {"delivery": {"mode": "background"}}


@pytest.fixture
def desk(monkeypatch):
    window = Window()
    monkeypatch.setattr(desktop, "Driver", lambda path: window)
    monkeypatch.setattr(desktop.time, "sleep", lambda _: None)
    return desktop.DesktopControls(None, MARK), window


def inspect(control):
    result = control.handle({"action": "inspect"})
    assert result["models"] == [A, B]
    assert result["levels"] == 3
    assert MARK not in json.dumps(result)
    return result["revision"]


def test_settings_roundtrip_and_replay(desk):
    control, window = desk
    first = inspect(control)
    assert window.page == "closed"
    change = {"action": "model", "revision": first, "model": B}
    second = control.handle(change)
    assert second["model"] == B
    assert second["revision"] != first
    with pytest.raises(Conflict):
        control.handle(change)
    third = control.handle(dict(action="effort", revision=second["revision"], level=1))
    assert (third["level"], third["effort"]) == (1, "Low")
    fourth = control.handle(dict(action="effort", revision=third["revision"], level=3))
    assert fourth["level"] == 3 and window.page == "closed"
    assert "Persistent" not in window.inputs


@pytest.mark.parametrize(
    "bad",
    [
        {"action": "inspect", "pid": 81},
        {"action": "click"},
        {"action": "model", "model": "not in list"},
        {"action": "effort", "level": True},
        {"action": "effort", "level": 4},
        {"action": "effort", "level": 0},
        {"action": "effort", "level": 2, "x": 150},
        {"action": "model", "model": A},
        {"action": "effort", "level": 3},
    ],
)
def test_no_arbitrary_actions(desk, bad):
    control, window = desk
    revision = inspect(control)
    window.inputs.clear()
    with pytest.raises(ValueError):
        control.handle(dict(bad, revision=revision))
    assert not window.inputs


@pytest.mark.parametrize("fault", ["marker", "window", "caption", "stale", "timeout", "partial", "busy"])
def test_binding_and_stale_snapshot(desk, fault):
    control, window = desk
    change = dict(action="model", revision=inspect(control), model=B)
    window.inputs.clear()
    if fault == "marker":
        window.marker = "other"
    if fault == "window":
        window.hwnd = 99
    if fault == "caption":
        window.caption = "Fork containing the same messages"
    if fault == "stale":
        window.level = 1
    if fault == "timeout":
        control.expiry = 0
    if fault == "partial":
        window.complete = False
    if fault == "busy":
        desktop._CONTROL.acquire()
    try:
        with pytest.raises(Conflict):
            control.handle(change)
        assert not window.inputs
    finally:
        if fault == "busy":
            desktop._CONTROL.release()


def test_no_click_after_switching_threads(desk):
    control, window = desk
    window.switch = True
    with pytest.raises(Conflict):
        inspect(control)
    assert len(window.inputs) == 1


@pytest.mark.parametrize("role", ["Edit", "Button", "ListItem"])
def test_draft_and_sidebar_text_cannot_bind(role):
    rows = [
        {"element_index": 1, "role": role},
        {"element_index": 2, "role": "Group", "parent_index": 1},
        {"element_index": 3, "role": "Text", "in_web_content": True, "label": MARK, "parent_index": 2},
    ]
    assert not desktop._has_message(rows, MARK)


def test_disabled_persistent_is_excluded_from_levels(desk, monkeypatch):
    control, window = desk
    original = window.snapshot

    def snapshot():
        result = original()
        for e in result["elements"]:
            if e["label"] == "Persistent":
                e["enabled"] = False
        return result

    monkeypatch.setattr(window, "snapshot", snapshot)
    inspect(control)


def test_duplicate_model_choices_refused(desk, monkeypatch):
    control, window = desk
    original = window.snapshot

    def snapshot():
        result = original()
        rows = result["elements"]
        if window.page == "choices":
            rows.append(dict(rows[-1], element_index=123))
        return result

    monkeypatch.setattr(window, "snapshot", snapshot)
    with pytest.raises(Conflict):
        inspect(control)
    assert window.model == A


def test_permission_prompt_must_be_handled_locally(desk):
    control, window = desk
    change = dict(action="effort", level=2, revision=inspect(control))
    window.modal = True
    with pytest.raises(Conflict):
        control.handle(change)
    assert window.page == "prompt" and window.inputs[-1] == "强度"
    with pytest.raises(Conflict):
        control.handle(change)
    assert window.inputs.count("强度") == 1


@pytest.mark.parametrize("change", [{"action": "effort", "level": 2}, {"action": "model", "model": B}])
def test_do_not_claim_success_when_input_did_not_work(desk, change):
    control, window = desk
    window.ignore = True
    with pytest.raises(Conflict):
        control.handle(dict(change, revision=inspect(control)))
