"""Run a single non-interactive Codex job with no user-selected command or path."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile
import threading
from contextlib import suppress
from pathlib import Path

_WINDOWS = os.name == "nt"
_FLAGS = subprocess.CREATE_NO_WINDOW if _WINDOWS else 0
_ANSWER_LIMIT = 2 * 1024 * 1024
_LOG_LIMIT = 32 * 1024
_MISSING = "未找到可用的 Codex CLI，请在电脑上安装并确认 codex 在 PATH 中"
_FORMAT = "Codex 返回格式不正确，请重试或减少本次试改条数"


def _paths():
    # shutil.which can implicitly search the current directory on Windows.
    cwd = Path.cwd().resolve()
    # The home directory often contains legitimate per-user installations.
    project = cwd not in {cwd.parent, Path.home().resolve()}
    directories = []
    for entry in os.get_exec_path():
        path = Path(entry.strip('"'))
        if not path.is_absolute():
            continue
        try:
            path = path.resolve()
        except (OSError, RuntimeError):
            continue
        if path == cwd or (project and path.is_relative_to(cwd)):
            continue
        directories.append(path)
    return directories


def _command(directories):
    def executable(path):
        return path.is_file() and os.access(path, os.X_OK)

    for folder in directories:
        binary = folder / ("codex.exe" if _WINDOWS else "codex")
        if executable(binary):
            return [str(binary)]
        if _WINDOWS and (folder / "codex.cmd").is_file():
            # Never pass a .cmd to CreateProcess. Invoke the installed npm
            # entry point directly so no batch parser ever sees our arguments.
            script = folder / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
            if script.is_file():
                for path in [folder, *directories]:
                    node = path / "node.exe"
                    if executable(node):
                        return [str(node), str(script)]
    raise ValueError(_MISSING)


def _stop(proc):
    if _WINDOWS:
        taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
        with suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(
                [str(taskkill), "/T", "/F", "/PID", str(proc.pid)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_FLAGS,
                timeout=5,
                check=False,
            )
    else:
        with suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
    with suppress(OSError, subprocess.TimeoutExpired):
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=3)


def _send(stream, data):
    with suppress(OSError), stream:
        stream.write(data)


def _drain(stream, tail):
    # Codex logs can include unpublished paragraphs. Never print or return them.
    with suppress(OSError), stream:
        while chunk := stream.read(8192):
            tail.extend(chunk)
            del tail[:-_LOG_LIMIT]


def _failure(tail):
    log = bytes(tail).lower()
    if any(
        token in log
        for token in (
            b"401 unauthorized",
            b"invalid_api_key",
            b"invalid api key",
            b"not logged in",
            b"codex login",
            b"sign in",
            b"authentication required",
            b"refresh_token",
            b"missing bearer",
            b"no api key",
            b"login required",
            b"failed to refresh",
        )
    ):
        return "Codex 尚未登录或登录已失效，请在电脑上执行 codex login 后重试"
    if any(token in log for token in (b"unexpected argument", b"unknown feature", b"unknown option")):
        return "当前 Codex CLI 不支持所需的隔离参数，请更新后重试"
    if b"rate limit" in log or b"usage limit" in log or b"quota exceeded" in log:
        return "Codex 已达到使用上限，请稍后重试"
    return "Codex 执行失败，请在电脑上检查登录、网络和 CLI 版本"


def _execute(directory, prompt, timeout):
    paths = _paths()
    command = [
        *_command(paths),
        "exec",
        "-C",
        str(directory),
        "--sandbox",
        "read-only",
        "--ephemeral",
        "--skip-git-repo-check",
        "--ignore-user-config",
        "--disable",
        "shell_tool",
        "--disable",
        "hooks",
        "--disable",
        "multi_agent",
        "--disable",
        "plugins",
        "-c",
        'web_search="disabled"',
        "-c",
        "project_doc_max_bytes=0",
        "--output-schema",
        "schema.json",
        "-o",
        "answer.json",
        "-",
    ]
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(map(str, paths))
    for key in ("NODE_OPTIONS", "NODE_PATH", "PWD", "OLDPWD"):
        env.pop(key, None)
    try:
        proc = subprocess.Popen(
            command,
            cwd=directory,
            env=env,
            shell=False,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=_FLAGS,
            start_new_session=not _WINDOWS,
        )
    except FileNotFoundError:
        raise ValueError(_MISSING) from None
    # Windows communicate() can block while writing stdin before its timeout
    # takes effect. Drain and feed on separate threads with a bounded log tail.
    tail = bytearray()
    reader = threading.Thread(target=_drain, args=(proc.stderr, tail), daemon=True)
    writer = threading.Thread(target=_send, args=(proc.stdin, prompt), daemon=True)
    try:
        reader.start()
        writer.start()
        status = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop(proc)
        raise ValueError("Codex 运行超时，请减少本次试改条数后重试") from None
    except BaseException:
        _stop(proc)
        raise
    finally:
        for thread in (reader, writer):
            if thread.ident is not None:
                thread.join(timeout=1)
    if status:
        raise ValueError(_failure(tail))


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError(_FORMAT)
    return result


def _read_answer(path, schema):
    if path.is_symlink() or not path.is_file():
        raise ValueError(_FORMAT)
    with path.open("rb") as stream:
        raw = stream.read(_ANSWER_LIMIT + 1)
    if len(raw) > _ANSWER_LIMIT:
        raise ValueError("Codex 返回内容过长，请减少本次试改条数")
    try:
        result = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
        # Reject escaped lone surrogates and non-finite numbers before storage.
        json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError):
        raise ValueError(_FORMAT) from None
    if not isinstance(result, dict) or not all(key in result for key in schema.get("required", [])):
        raise ValueError(_FORMAT)
    return result


def run_codex(prompt: str, schema: dict, timeout: int = 300) -> dict:
    """Supply UTF-8 text on stdin. The caller must still verify all proposed changes."""
    if (
        not isinstance(prompt, str)
        or not isinstance(schema, dict)
        or type(timeout) not in (float, int)
        or not 0 < timeout <= threading.TIMEOUT_MAX
    ):
        raise ValueError("Codex 任务参数无效")
    try:
        payload = prompt.encode("utf-8")
        spec = json.dumps(schema, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise ValueError("Codex 输入或输出约束格式无效") from None
    try:
        with tempfile.TemporaryDirectory(prefix="inkproof-", ignore_cleanup_errors=True) as tmp:
            directory = Path(tmp).resolve()
            (directory / "schema.json").write_bytes(spec)
            _execute(directory, payload, timeout)
            return _read_answer(directory / "answer.json", schema)
    except OSError:
        raise ValueError("无法启动 Codex 或读写临时目录，请在电脑上检查安装和权限") from None
