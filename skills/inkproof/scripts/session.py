"""Bind an InkProof relay to one project. Run with the trusted InkProof Python and -I."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
from contextlib import closing
from ipaddress import IPv4Address
from pathlib import Path

try:
    from inkproof import cli, relay, remote
    from inkproof.pairing import ACCESS_DIR, Pairing, access_folder
    from inkproof.server import ReviewServer, addresses, funnel_origin, secure_origin
    from inkproof.store import Workspace
except ImportError:
    sys.exit("请使用已安装 InkProof 0.6 的可信 Python 环境运行此脚本，详见 docs/codex-skill.md。")


def emit(**fields):
    print(json.dumps(fields, ensure_ascii=False), flush=True)


def channel(project, alias, expected, title):
    """Never read a manuscript or initialize over a pre-existing project directory."""
    if not project.is_absolute() or not project.is_dir():
        raise ValueError("--project 需要当前项目根目录的绝对路径")
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,39}", alias):
        raise ValueError("通道名仅用小写英文字母、数字和连字符")
    parent = project.resolve(strict=True)
    root = parent / (".inkproof-review" + ("" if alias == "main" else "-" + alias))
    if root.is_symlink() or root.resolve() != root:
        raise ValueError("拒绝使用链接到其他目录的通道")
    desk = Workspace(root, expected)
    fresh = not root.exists()
    if fresh:
        if title is None or expected:
            raise ValueError("本轮通道不存在，请检查项目目录和通道名")
        desk.init(relay.create(title), None)
    if not desk.file.is_file() or desk.file.is_symlink():
        raise ValueError("已有目录缺少安全的通道数据库，请指定其他 --channel")
    # Workspace.read() on a legacy document would also read its source file.
    with closing(sqlite3.connect(desk.file.as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT record FROM desk").fetchone()
    state = json.loads(row[0]) if row else {}
    if not isinstance(state, dict) or state.get("mode") != "relay":
        raise ValueError("此目录不是中转通道，请指定其他 --channel")
    if not re.fullmatch("[a-f0-9]{16}", str(state.get("round", ""))):
        raise ValueError("通道缺少有效的轮次编号")
    if expected and state["round"] != expected:
        raise ValueError("轮次不匹配，已取消操作")
    if title is not None:
        emit(
            created=fresh,
            name=state["name"],
            round=state["round"],
            items=len(state["items"]),
            path=str(root),
        )
    return desk


def invite(folder, pairing, url, kind):
    """Only a private, local PNG contains the one-time code. Do not log it."""
    import segno

    path = folder / f"pair-{kind}.png"
    code = segno.make(url + "pair/" + pairing.issue(), micro=False)
    tmp = tempfile.NamedTemporaryFile(dir=folder, delete=False)
    name = Path(tmp.name)
    try:
        with tmp:
            code.save(tmp, kind="png", scale=7)
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)
    return {"qr": str(path), "minutes": pairing.invite_seconds // 60}


def lan_info(folder, host, port):
    from inkproof.tls import fingerprint

    host = str(IPv4Address(host))
    ca = folder / host / "InkProof-CA.crt"
    return dict(url=secure_origin(host, port) + "/", ca=str(ca), sha256=fingerprint(ca))


def serve_lan(desk, host, port):
    from inkproof.tls import local_certificate

    if not host:
        choices = addresses()
        if len(choices) != 1:
            raise ValueError("无法唯一确定局域网地址，请用 --host 指定电脑的局域网 IPv4 地址")
        host = choices[0]
    if not 0 <= port <= 65535:
        raise ValueError("端口无效")
    folder = access_folder(desk.root)
    marker = folder / "skill-lan.json"
    with closing(sqlite3.connect(folder / "skill-lan.lock", timeout=0.2)) as guard:
        try:
            guard.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            raise ValueError("本通道已有局域网服务，请运行 info --lan") from exc
        marker.unlink(missing_ok=True)
        cert, key, _ = local_certificate(desk.root, host)
        with ReviewServer(desk, host, port, tls=(cert, key)) as web:
            info = lan_info(folder, host, web.server_port)
            qr = invite(folder, web.pairing, web.link(), "lan")
            remote._write(marker, json.dumps([host, web.server_port]))
            try:
                emit(ready=True, **info, **qr)
                web.timeout = 0.5
                while marker.is_file():
                    web.handle_request()
            finally:
                marker.unlink(missing_ok=True)


def connection(desk, action, options):
    parser = argparse.ArgumentParser(prog=action)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--lan", action="store_true")
    mode.add_argument("--remote", action="store_true")
    if action == "serve":
        parser.add_argument("--host")
        parser.add_argument("--port", type=int)
    args = parser.parse_args(options)
    folder = desk.root / ACCESS_DIR
    if folder.is_symlink() or folder.resolve() != folder:
        raise ValueError("不能使用指向其他目录的配对数据")
    if action == "serve":
        if args.remote:
            if args.host or args.port is not None:
                parser.error("远程模式不接受 --host 或 --port")
            return remote.serve_remote(desk, page=True)
        port = args.port if args.port is not None else 20000 + int(desk.expected, 16) % 20000
        return serve_lan(desk, args.host, port)
    if args.remote:
        if action == "stop":
            return remote.stop_remote(desk)
        origin = funnel_origin(remote._active_site(desk).read_text(encoding="utf-8"))
        info = {"url": origin + "/"}
    else:
        marker = folder / "skill-lan.json"
        lock = folder / "skill-lan.lock"
        if not marker.is_file() or not lock.is_file() or marker.is_symlink():
            raise ValueError("本通道尚无就绪的 Skill 局域网入口")
        with closing(sqlite3.connect(lock, timeout=0.1)) as guard:
            try:
                guard.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc):
                    raise
            else:
                raise ValueError("局域网入口已停止")
        if action == "stop":
            marker.unlink()
            return emit(stopping=True)
        host, port = json.loads(marker.read_text(encoding="utf-8"))
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("本地地址文件无效")
        info = lan_info(folder, host, port)
        origin = None
    if action == "pair":
        pairing = Pairing(desk.root, remote_origin=origin)
        info.update(invite(folder, pairing, info["url"], "remote" if args.remote else "lan"))
    emit(ready=True, **info)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--channel", default="main")
    parser.add_argument("--round")
    web = {"serve", "info", "pair", "stop"}
    actions = web | {"open", "inbox", "send", "status", "ack", "devices", "revoke"}
    parser.add_argument("action", choices=sorted(actions))
    parser.add_argument("options", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.action == "open":
        if len(args.options) != 1 or args.round is not None:
            parser.error("open 需要一个主题，不带 --round")
        channel(args.project, args.channel, None, args.options[0])
        return 0
    if not args.round:
        parser.error("需要 open 返回的 --round")
    desk = channel(args.project, args.channel, args.round, None)
    if args.action in web:
        return connection(desk, args.action, args.options)
    return cli.main(["-w", str(desk.root), "--round", args.round, args.action, *args.options])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, sqlite3.Error, ImportError) as error:
        sys.exit(f"InkProof · {error}")
