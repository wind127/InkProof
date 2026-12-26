"""Synthetic MCP peer only. No installed driver, account or desktop needed."""

import os
import sys
from pathlib import Path

import pytest

from inkproof import desktop_driver as driver
from inkproof.errors import Conflict

_CLICK = dict(scope="window", delivery_mode="background", ui_tree_revision=3)
_POINT = dict(pid=10, window_id=20, x=10, y=0, coordinate_space={"width": 100, "height": 80})
_LIST = dict(app="ChatGPT", on_screen_only=True)
_PEER = """
import json, sys, time
def receive():
    return json.loads(sys.stdin.buffer.readline())
def respond(**obj):
    print(json.dumps(dict(jsonrpc="2.0", **obj)))
init = receive()
assert init["jsonrpc"] == "2.0" and init["method"] == "initialize"
assert init["params"]["protocolVersion"] == "2025-06-18"
assert init["params"]["capabilities"] == {} and init["params"]["clientInfo"]["name"]
respond(id=init["id"], result={"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}})
ready = receive()
assert ready["method"] == "notifications/initialized" and "id" not in ready
"""


@pytest.fixture
def binary(monkeypatch, tmp_path):
    work = tmp_path / "review"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(driver, "_WINDOWS", True)
    path = tmp_path / "test tools" / "cua-driver.exe"
    path.parent.mkdir()
    path.touch(mode=0o755)
    monkeypatch.setenv("INKPROOF_CUA_DRIVER", str(path))
    return path


def mock_driver(monkeypatch, binary, script):
    popen = driver.subprocess.Popen

    def launch(cmd, **options):
        assert cmd == [str(binary), "mcp", "--legacy-mcp", "--direct"]
        assert options["shell"] is False
        assert options["stderr"] == driver.subprocess.DEVNULL
        if os.name == "nt":
            assert options["creationflags"] & driver.subprocess.CREATE_NO_WINDOW
        proc = popen([sys.executable, "-I", "-B", "-u", "-c", script], **options)
        children.append(proc)
        return proc

    children = []
    monkeypatch.setattr(driver.subprocess, "Popen", launch)
    return children


def test_driver_lookup(monkeypatch, binary):
    project = Path.cwd()
    nested = project / "bin"
    nested.mkdir()
    for path in (nested, project):
        (path / binary.name).touch(mode=0o755)
    unsafe = os.pathsep.join(["", ".", "bin", str(project), str(nested)])
    monkeypatch.setenv("PATH", unsafe)
    assert driver.driver_path() == binary
    monkeypatch.delenv("INKPROOF_CUA_DRIVER")
    with pytest.raises(ValueError):
        driver.driver_path()
    monkeypatch.setenv("PATH", unsafe + os.pathsep + str(binary.parent))
    assert driver.driver_path() == binary
    for value in ("bin/cua-driver.exe", str(binary.with_suffix(".cmd")), str(project / binary.name)):
        monkeypatch.setenv("INKPROOF_CUA_DRIVER", value)
        with pytest.raises(ValueError):
            driver.driver_path()
    monkeypatch.setattr(driver, "_WINDOWS", False)
    monkeypatch.setenv("INKPROOF_CUA_DRIVER", str(binary))
    with pytest.raises(ValueError, match="Windows"):
        driver.driver_path()


def test_launch_failure_does_not_leak_path(monkeypatch, binary):
    def fail(*args, **kwargs):
        raise OSError(f"private {binary}")

    monkeypatch.setattr(driver.subprocess, "Popen", fail)
    with pytest.raises(ValueError, match="无法启动") as exc, driver.Driver(binary):
        pytest.fail("started")
    assert str(binary) not in str(exc.value)


def test_handshake_mismatch_reaps_process(monkeypatch, binary):
    children = mock_driver(
        monkeypatch, binary, _PEER.replace('"protocolVersion": "2025-06-18"', '"protocolVersion": "old"')
    )
    with pytest.raises(Conflict), driver.Driver(binary):
        pytest.fail("accepted invalid handshake")
    assert children[0].poll() is not None


def test_calls_and_cleanup(monkeypatch, binary):
    program = (
        _PEER
        + """
for i in range(4):
    req = receive()
    assert req["method"] == "tools/call" and req["id"] == init["id"] + i + 1
    respond(method="notifications/progress", params={})
    content = dict(req["params"], delivery={"mode": "background"})
    if content["name"] == "get_window_state":
        content["image"] = "x" * 3000000
    respond(id=req["id"], result={"structuredContent":content})
"""
    )
    children = mock_driver(monkeypatch, binary, program)
    with driver.Driver(binary) as client:
        assert client.call("list_windows", **_LIST)["arguments"] == _LIST
        state = client.call(
            "get_window_state",
            pid=10,
            window_id=20,
            include_screenshot=True,
            max_image_dimension=0,
            max_elements=3000,
            timeout_ms=5000,
            tree_format="elements",
            query="模型",
        )
        assert state["arguments"]["query"] == "模型" and len(state["image"]) == 3000000
        for target in (_POINT, {"element_token": "element1"}):
            assert client.call("click", **_CLICK, **target)["arguments"] == _CLICK | target
    assert children[0].poll() is not None


@pytest.mark.parametrize(
    "name, args",
    [
        ("type", {"text": "test"}),
        ("list_windows", {}),
        ("list_windows", _LIST | {"app": "Other"}),
        ("get_window_state", {"pid": True, "window_id": 1}),
        ("get_window_state", {"pid": 1, "window_id": 1, "activate": True}),
        ("get_window_state", {"pid": 1, "window_id": 1, "max_image_dimension": False}),
        ("click", _CLICK | _POINT | {"delivery_mode": "foreground"}),
        ("click", _CLICK | _POINT | {"scope": "screen"}),
        ("click", _CLICK | _POINT | {"x": 100}),
        ("click", _CLICK | _POINT | {"element_token": "extra"}),
        ("click", _CLICK | {"element_token": "token", "allow_foreground": False}),
    ],
)
def test_invalid_requests_never_sent(monkeypatch, binary, name, args):
    client = driver.Driver(binary)
    monkeypatch.setattr(client, "_rpc", lambda *_: pytest.fail("sent unsafe request"))
    with pytest.raises(ValueError):
        client.call(name, **args)


@pytest.mark.parametrize(
    "reply",
    [
        'print("private")',
        'respond(id=999, result={"structuredContent":{"delivery":{"mode":"background"}}})',
        'respond(id=req["id"], error={"code": -1, "message": "private"})',
        'respond(id=req["id"], result={"isError":True, "content":["private"]})',
        'respond(id=req["id"], result={"content":["private"]})',
        'respond(id=req["id"], result={"structuredContent":{}})',
        'respond(id=req["id"], result={"structuredContent":{"delivery":{"mode":"foreground"}}})',
        'print("x" * 4096)',
        "sys.exit(2)",
    ],
)
def test_bad_responses_fail_closed(monkeypatch, binary, reply):
    monkeypatch.setattr(driver, "_MAX_LINE", 2048)
    children = mock_driver(
        monkeypatch, binary, _PEER + 'req = receive()\nprint("private", file=sys.stderr)\n' + reply
    )
    with pytest.raises(Conflict) as exc, driver.Driver(binary) as client:
        client.call("click", **_CLICK, **_POINT)
    assert "private" not in str(exc.value)
    assert children[0].poll() is not None


@pytest.mark.parametrize("script", ["import time; time.sleep(30)", _PEER + "receive(); time.sleep(30)"])
def test_timeout_reaps_child(monkeypatch, binary, script):
    children = mock_driver(monkeypatch, binary, script)
    monkeypatch.setattr(driver, "_TIMEOUT", 0.5)
    with pytest.raises(Conflict, match="超时"), driver.Driver(binary) as client:
        client.call("list_windows", **_LIST)
    assert children[0].poll() is not None
