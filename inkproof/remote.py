"""Supervise the optional, per-workspace Tailscale Funnel process."""

from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import subprocess
import sysconfig
import tempfile
import threading
import time
from contextlib import closing, contextmanager, suppress
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from .pairing import Pairing, access_folder
from .server import ReviewServer, funnel_origin, show_invite


def _helper():
    # Never run a same-named program from a manuscript directory or arbitrary PATH.
    binary = "inkproof-funnel" + (".exe" if os.name == "nt" else "")
    path = Path(sysconfig.get_path("scripts")) / binary
    if not path.is_file():
        raise ValueError(f"缺少远程组件 {path}，请按 docs/remote.md 安装。局域网模式无需此组件")
    return path


def _channel(desk):
    state, _ = desk.read()
    if state.get("mode") != "relay":
        raise ValueError("仅支持独立的中转通道，请先运行 inkproof relay")
    alias = hashlib.sha256(state["round"].encode("ascii")).hexdigest()[:10]
    return access_folder(desk.root), "inkproof-" + alias


def _write(path, text):
    # A Windows browser may briefly hold the dashboard open during its refresh.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as out:
        out.write(text)
    try:
        for delay in (0.02, 0.05, 0.1, 0.25, 0.5):
            try:
                os.replace(out.name, path)
                return
            except PermissionError:
                time.sleep(delay)
        os.replace(out.name, path)
    finally:
        Path(out.name).unlink(missing_ok=True)


def _page(folder, message, *, link="", qr="", waiting=True):
    image = ""
    if qr:
        import segno

        image = segno.make(qr, micro=False).svg_inline(scale=5, border=4, dark="#112e28")
    anchor = ""
    if link:
        title = link if qr else "前往 Tailscale 授权"
        anchor = f'<a href="{escape(link)}" target="_blank" rel="noreferrer">{escape(title)}</a>'
    refresh = '<meta http-equiv="refresh" content="5">' if waiting else ""
    _write(
        folder / "remote.html",
        f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">{refresh}
<meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width">
<title>InkProof 手机审阅台 · 远程连接</title>
<style>body{{font:17px/1.75 system-ui,sans-serif;background:#f3f7f6;color:#162e30;margin:0}}
main{{max-width:32rem;margin:7vh auto;padding:2rem;background:white;border-radius:1rem}}
b,a{{color:#086457}}a{{display:block;overflow-wrap:anywhere}}svg{{max-width:100%;height:auto}}
small{{color:#516864}}h1{{font-size:1.5rem}}</style>
<main><b>InkProof · 手机审阅台</b><h1>手机远程访问</h1><p>{escape(message)}</p>{anchor}{image}
<p><small>仅在自己的电脑上打开此页。请勿转发授权链接或配对码。</small></p></main></html>""",
    )


@contextmanager
def _exclusive(folder):
    with closing(sqlite3.connect(folder / "funnel.lock", timeout=0.1)) as guard:
        try:
            guard.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            raise ValueError("本轮已有远程服务运行，请使用 pair --remote --qr 添加设备") from exc
        site = folder / "remote-origin"
        site.unlink(missing_ok=True)
        try:
            yield
        finally:
            site.unlink(missing_ok=True)


@contextmanager
def _process(binary, folder, name):
    state = folder / "tailscale"
    if state.is_symlink():
        raise ValueError("远程节点目录不能是符号链接")
    state.mkdir(mode=0o700, exist_ok=True)
    with subprocess.Popen(
        [str(binary), str(state), name],
        cwd=folder,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        try:
            yield process
        finally:
            with suppress(BrokenPipeError):
                process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.terminate()


def _wait_origin(process, folder, page):
    for line in process.stdout:
        kind, _, value = line.strip().partition(" ")
        if kind == "origin":
            return funnel_origin(value)
        if kind == "issuing":
            message = "正在确认证书，首次签发可能需要一两分钟。"
            if page:
                _page(folder, message)
            else:
                print(message, flush=True)
            continue
        if kind == "error" and value == "approval":
            raise ValueError("授权未完成或已超时，请检查网络、节点审批和 HTTPS、Funnel 权限")
        if kind == "error" and value == "certificate":
            raise ValueError("未能获取 HTTPS 证书，请检查 Tailscale 的 HTTPS 设置，稍后再试")
        if kind not in ("login", "enable"):
            break
        parsed = urlsplit(value)
        if parsed.scheme != "https" or parsed.netloc not in ("login.tailscale.com", "tailscale.com"):
            raise ValueError("远程组件返回了无法识别的授权网址")
        message = (
            "请在电脑上登录 Tailscale，授权此通道的专用节点。完成后本页会自动更新。"
            if kind == "login"
            else "请在 Tailscale 允许 HTTPS 和 Funnel，完成后本页会自动更新。"
        )
        if page:
            _page(folder, message, link=value)
        else:
            print(message, value, sep="\n", flush=True)
    raise ValueError("无法连接 Tailscale，请检查网络和节点授权后重新启动")


def _run_bridge(process, desk, folder, qr, page, *, desktop=None):
    origin = _wait_origin(process, folder, page)
    with ReviewServer(desk, "127.0.0.1", 0, remote_origin=origin, desktop=desktop) as web:
        web.bridge_key = secrets.token_hex(32).encode("ascii")
        process.stdin.write(f"{web.server_port} {web.bridge_key.decode()}\n")
        process.stdin.flush()
        if process.stdout.readline().strip() != "ready":
            raise ValueError("Funnel 未能开启，请检查 HTTPS 证书与 Funnel 使用权限")
        _write(folder / "remote-origin", origin)
        print("手机固定首页", web.link(), flush=True)
        if page:
            invite = web.link() + "pair/" + web.pairing.issue()
            _page(
                folder,
                "用手机系统相机扫码，在常用浏览器点「配对并打开」。配对码十分钟内有效。配对后收藏下方首页。",
                link=web.link(),
                qr=invite,
                waiting=False,
            )
        elif qr:
            show_invite(web.pairing, web.link(), True)
        print("新设备可用 pair --remote --qr 配对。按 Ctrl+C 停止远程服务。", flush=True)
        # Never keep the backend listening after the authenticated transport exits.
        worker = threading.Thread(target=web.serve_forever, daemon=True)
        worker.start()
        try:
            while process.poll() is None:
                worker.join(timeout=1)
                if not (folder / "remote-origin").exists():
                    return
                if not worker.is_alive():
                    break
        finally:
            web.shutdown()
            worker.join(5)
        raise ValueError("远程连接服务已停止，请重新运行 serve --remote")


def serve_remote(desk, *, qr=False, page=False, desktop=None):
    folder, name = _channel(desk)
    binary = _helper()
    with _exclusive(folder), _process(binary, folder, name) as process:
        print("仅发布本轮中转页面。公开证书中的节点名为", name, flush=True)
        status = "远程服务已停止"
        if page:
            _page(folder, "正在连接 Tailscale，请保持电脑联网。")
            print("请在这台电脑上打开", folder / "remote.html", flush=True)
        try:
            _run_bridge(process, desk, folder, qr, page, desktop=desktop)
        except ValueError as exc:
            status = str(exc)
            raise
        finally:
            if page:
                _page(folder, status + "。请在电脑上重新启动本轮远程服务。", waiting=False)


def _active_site(desk):
    folder, _ = _channel(desk)
    site = folder / "remote-origin"
    if not site.is_file() or site.is_symlink() or not (folder / "funnel.lock").is_file():
        raise ValueError("本轮远程服务尚未就绪，请先运行 serve --remote")
    # After a crash a stale origin file can remain, but SQLite releases its lock.
    with closing(sqlite3.connect(folder / "funnel.lock", timeout=0.1)) as guard:
        try:
            guard.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc):
                raise
        else:
            raise ValueError("本轮远程服务已停止，请先运行 serve --remote")
    return site


def stop_remote(desk):
    # The readiness marker is private to this relay. Only its owner watches it.
    site = _active_site(desk)
    site.unlink()
    print("已请求关闭本轮远程入口。局域网服务和配对记录保留。")


def pair_remote(desk, qr):
    origin = funnel_origin(_active_site(desk).read_text(encoding="utf-8"))
    pairing = Pairing(desk.root, remote_origin=origin)
    print("固定首页", origin + "/")
    show_invite(pairing, origin + "/", qr)
