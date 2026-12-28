"""Run with python -I after a non-editable install to check the distributed package."""

import json
import os
import subprocess
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory

import inkproof


def main():
    package = Path(inkproof.__file__).resolve().parent
    assert package == Path(sysconfig.get_path("purelib")).resolve() / "inkproof", package
    for name in (
        "index.html",
        "style.css",
        "server-text.js",
        "i18n.js",
        "app.js",
        "relay.css",
        "relay.js",
    ):
        assert (package / "static" / name).read_bytes(), name

    cli = Path(sysconfig.get_path("scripts")) / ("inkproof.exe" if os.name == "nt" else "inkproof")
    env = dict(os.environ, PYTHONPATH="", PYTHONUTF8="1")
    with TemporaryDirectory() as tmp:

        def run(*args, data=None):
            return subprocess.check_output(
                [str(cli), *args], cwd=tmp, env=env, input=data, encoding="utf-8", timeout=15
            )

        assert "inkproof inbox" in run("guide")
        item = {"id": "R1", "title": "导出提示", "text": "请说明保存位置。"}
        data = json.dumps({"requestId": "smoke", "items": [item]}, ensure_ascii=False)
        start = json.loads(run("relay", "安装检查", "--items", "-", data=data))
        state = json.loads(run("status"))
        assert state["mode"] == "relay" and state["round"] == start["round"]
        assert state["items"][0]["messages"][0]["text"] == item["text"]
    print("PASS installed wheel: static assets, CLI guide and relay")


if __name__ == "__main__":
    main()
