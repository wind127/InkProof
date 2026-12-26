"""A local, single-client MCP connection for background Codex window controls only."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from contextlib import suppress
from pathlib import Path

from .errors import Conflict
from .runner import _paths

_WINDOWS = os.name == "nt"
_FLAGS = subprocess.CREATE_NO_WINDOW if _WINDOWS else 0
_NAME = "cua-driver.exe"
_VERSION = "2025-06-18"
_TIMEOUT = 12
_MAX_LINE = 32 * 1024 * 1024
_UNAVAILABLE = "未找到可信的 cua-driver.exe，请检查电脑端的 INKPROOF_CUA_DRIVER 或 PATH"
_FAILED = "无法确认 Codex 桌面端状态，请在电脑上核对后刷新"
_STATE_OPTIONS = {
    "max_image_dimension": 0,
    "max_elements": 3000,
    "timeout_ms": 5000,
    "tree_format": "elements",
}


def _binary(path: Path) -> Path | None:
    if not _WINDOWS:
        raise ValueError("桌面端控制仅支持 Windows")
    if not path.is_absolute() or path.name.casefold() != _NAME:
        return None
    try:
        cwd = Path.cwd().resolve()
        path = path.resolve(strict=True)
        if path.parent == cwd or (
            cwd not in (cwd.parent, Path.home().resolve()) and path.is_relative_to(cwd)
        ):
            return None
        if path.name.casefold() == _NAME and path.is_file() and os.access(path, os.X_OK):
            return path
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def driver_path() -> Path:
    if not _WINDOWS:
        raise ValueError("桌面端控制仅支持 Windows")
    configured = os.environ.get("INKPROOF_CUA_DRIVER")
    candidates = (
        [Path(configured)] if configured is not None else (folder / _NAME for folder in _paths())
    )
    for candidate in candidates:
        if path := _binary(candidate):
            return path
    raise ValueError(_UNAVAILABLE)


def _integer(value, minimum=1):
    return type(value) is int and value >= minimum


def _allowed(name, args):
    if name == "list_windows":
        return args.get("on_screen_only") is True and (
            (args.keys() == {"app", "on_screen_only"} and args["app"] in ("Codex", "ChatGPT"))
            or (args.keys() == {"pid", "on_screen_only"} and _integer(args["pid"]))
        )
    window = _integer(args.get("pid")) and _integer(args.get("window_id"))
    if name == "get_window_state":
        return (
            window
            and args.keys() <= {"pid", "window_id", "include_screenshot", "query", *_STATE_OPTIONS}
            and type(args.get("include_screenshot", False)) is bool
            and isinstance(args.get("query", ""), str)
            and all(
                type(args.get(k, v)) is type(v) and args.get(k, v) == v
                for k, v in _STATE_OPTIONS.items()
            )
        )
    if (
        name != "click"
        or args.get("scope") != "window"
        or args.get("delivery_mode") != "background"
        or not _integer(args.get("ui_tree_revision"), 0)
    ):
        return False
    target = args.keys() - {"scope", "delivery_mode", "ui_tree_revision"}
    if target == {"element_token"}:
        return isinstance(args["element_token"], str) and bool(args["element_token"].strip())
    if not window or target != {"pid", "window_id", "x", "y", "coordinate_space"}:
        return False
    size = args["coordinate_space"]
    return (
        isinstance(size, dict)
        and size.keys() == {"width", "height"}
        and _integer(size["width"])
        and _integer(size["height"])
        and _integer(args["x"], 0)
        and args["x"] < size["width"]
        and _integer(args["y"], 0)
        and args["y"] < size["height"]
    )


def _send(proc, **message):
    proc.stdin.write(
        json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False).encode("utf-8") + b"\n"
    )
    proc.stdin.flush()


def _exchange(proc, request_id, method, params, reply):
    # One worker per request. Discard notifications in place and never persist window data.
    try:
        _send(proc, id=request_id, method=method, params=params)
        while True:
            line = proc.stdout.readline(_MAX_LINE + 1)
            if len(line) > _MAX_LINE or not line.endswith(b"\n"):
                return
            packet = json.loads(line.decode("utf-8"))
            if not isinstance(packet, dict) or packet.get("jsonrpc") != "2.0":
                return
            if "method" in packet:
                if "id" not in packet:
                    continue
                return
            if type(packet.get("id")) is not int or packet["id"] != request_id or "error" in packet:
                return
            result = packet.get("result")
            if not isinstance(result, dict) or result.get("isError", False) is not False:
                return
            if method == "initialize":
                if result.get("protocolVersion") != _VERSION:
                    return
                _send(proc, method="notifications/initialized")
            reply.append(result)
            return
    except (OSError, ValueError, RecursionError):
        return


class Driver:
    def __init__(self, path: Path):
        self.path = path
        self._proc = None
        self._serial = 0

    def __enter__(self):
        path = _binary(self.path)
        if path is None:
            raise ValueError(_UNAVAILABLE)
        try:
            self._proc = subprocess.Popen(
                [str(path), "mcp", "--legacy-mcp", "--direct"],
                cwd=path.parent,
                shell=False,
                creationflags=_FLAGS,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            raise ValueError("无法启动桌面控制，请检查电脑端的 cua-driver.exe 安装和权限") from None
        try:
            self._rpc(
                "initialize",
                {
                    "protocolVersion": _VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "inkproof", "version": "1"},
                },
            )
            return self
        except BaseException:
            self._close()
            raise

    def __exit__(self, *_):
        self._close()

    def _close(self):
        proc, self._proc = self._proc, None
        if proc is None:
            return
        with suppress(OSError):
            proc.stdin.close()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            with suppress(OSError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait(timeout=2)
        with suppress(OSError):
            proc.stdout.close()

    def _rpc(self, method, params):
        if self._proc is None:
            raise Conflict(_FAILED)
        self._serial += 1
        reply = []
        worker = threading.Thread(
            target=_exchange, args=(self._proc, self._serial, method, params, reply), daemon=True
        )
        worker.start()
        worker.join(_TIMEOUT)
        if worker.is_alive():
            with suppress(OSError):
                self._proc.kill()
            worker.join(1)
            self._close()
            raise Conflict("桌面端响应超时，请核对当前设置后刷新")
        if not reply:
            raise Conflict(_FAILED)
        return reply[0]

    def call(self, name, **arguments) -> dict:
        if not _allowed(name, arguments):
            raise ValueError("仅允许读取 Codex 窗口或在指定窗口后台点击")
        result = self._rpc("tools/call", {"name": name, "arguments": arguments})
        data = result.get("structuredContent")
        if not isinstance(data, dict):
            raise Conflict(_FAILED)
        if name == "click":
            delivery = data.get("delivery")
            if not isinstance(delivery, dict) or delivery.get("mode") != "background":
                raise Conflict(_FAILED)
        return data
