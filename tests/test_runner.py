"""No Codex account, model calls or network required."""

import os
import sys
from pathlib import Path

import pytest

from inkproof import runner

_PROMPT = '未公开论文\n--sandbox danger-full-access & "秘密"'
_SCHEMA = {"type": "object", "required": ["changes"]}


def fake_cli(monkeypatch, program):
    # A real child exercises binary pipes, exit codes, cleanup and deadlines.
    monkeypatch.setattr(runner, "_command", lambda paths: [sys.executable, "-I", "-c", program])


def test_stdin_and_workspace(monkeypatch):
    fake_cli(
        monkeypatch,
        r"""
import json,sys
from pathlib import Path
args = sys.argv[1:]
assert args[:2] == ["exec", "-C"]
assert Path.cwd().resolve() == Path(args[2]).resolve()
assert list(Path.cwd().iterdir()) == [Path.cwd() / "schema.json"]
assert args[3:5] == ["--sandbox", "read-only"]
assert args[-5:] == ["--output-schema", "schema.json", "-o", "answer.json", "-"]
assert {"--ephemeral", "--skip-git-repo-check", "--ignore-user-config"} <= set(args)
assert {"hooks", "plugins", "shell_tool", "multi_agent"} <= {args[i+1] for i, arg in enumerate(args) if arg == "--disable"}
assert 'web_search="disabled"' in args and "project_doc_max_bytes=0" in args
data = sys.stdin.buffer.read().decode("utf-8")
assert data not in args
schema = json.loads(Path("schema.json").read_bytes())
Path("answer.json").write_bytes(json.dumps({"changes":[data,schema],"cwd":str(Path.cwd())},ensure_ascii=False).encode())
""",
    )
    reply = runner.run_codex(_PROMPT, _SCHEMA)
    assert reply["changes"] == [_PROMPT, _SCHEMA]
    assert not Path(reply["cwd"]).exists()


@pytest.mark.parametrize(
    "program, expected",
    [
        ("pass", "格式"),
        ("open('answer.json','wb').write(b'bad json')", "格式"),
        ("open('answer.json','wb').write(b'[]')", "格式"),
        ("open('answer.json','wb').write(b'{}')", "格式"),
        ("open('answer.json','wb').write(b'{\"changes\": NaN}')", "格式"),
        ("open('answer.json','wb').write(b'{\"changes\":[],\"changes\":1}')", "格式"),
        ("open('answer.json','wb').write(b'{\"changes\":\"\\\\ud800\"}')", "格式"),
        ("open('answer.json','wb').write(b'x'*3000000)", "过长"),
        ("import sys;sys.stderr.write('unexpected argument');sys.exit(2)", "更新"),
        ("import sys;sys.stderr.write('rate limit');sys.exit(1)", "上限"),
        (
            "import sys;sys.stderr.buffer.write(sys.stdin.buffer.read()+b'x'*100000+b'401 Unauthorized');sys.exit(1)",
            "登录",
        ),
        (
            "import sys;sys.stderr.buffer.write(sys.stdin.buffer.read()+b'private failure');sys.exit(1)",
            "执行失败",
        ),
    ],
)
def test_failures_are_safe(monkeypatch, program, expected):
    fake_cli(monkeypatch, program)
    with pytest.raises(ValueError, match=expected) as exc:
        runner.run_codex(_PROMPT, _SCHEMA)
    assert "秘密" not in str(exc.value)
    assert "private failure" not in str(exc.value)
    assert sys.executable not in str(exc.value)


def test_timeout_even_when_child_never_reads(monkeypatch):
    fake_cli(monkeypatch, "import time; time.sleep(30)")
    with pytest.raises(ValueError, match="超时"):
        runner.run_codex("A" * 2_000_000, _SCHEMA, timeout=0.3)


def test_missing_cli_rejects_local_executables(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    sub = tmp_path / "sub"
    sub.mkdir()
    for name in ("codex", "codex.exe", "codex.cmd"):
        for folder in (tmp_path, sub):
            (folder / name).touch(mode=0o755)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "sub", str(tmp_path), str(sub)]))
    with pytest.raises(ValueError, match="未找到"):
        runner.run_codex(_PROMPT, _SCHEMA)


def test_windows_npm_wrapper_is_not_executed(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "_WINDOWS", True)
    (tmp_path / "codex.cmd").touch()
    with pytest.raises(ValueError, match="未找到"):
        runner._command([tmp_path])
    node = tmp_path / "node.exe"
    node.touch(mode=0o755)
    script = tmp_path / "node_modules/@openai/codex/bin/codex.js"
    script.parent.mkdir(parents=True)
    script.touch()
    assert runner._command([tmp_path]) == [str(node), str(script)]
    native = tmp_path / "codex.exe"
    native.touch(mode=0o755)
    assert runner._command([tmp_path]) == [str(native)]
