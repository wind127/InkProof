"""Command-line exchange protocol used by the author and their coding assistant."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from . import channel
from .pairing import ACCESS_DIR, Pairing
from .server import check_desktop_access, secure_origin, serve, show_invite, unique_fields
from .store import Workspace, read_source


def _packet(path):
    raw = sys.stdin.buffer.read(8_388_609) if path == "-" else read_source(Path(path))
    if len(raw) > 8_388_608:
        raise ValueError("一次最多导入 8 MiB，请分批提交")

    packet = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_fields)
    if not isinstance(packet, dict):
        raise ValueError("请输入一个 JSON 对象")
    return packet


def parser():
    cli = argparse.ArgumentParser(
        prog="inkproof", description="InkProof 手机审阅台 · 在手机与原 AI 会话间收发意见和修改结果"
    )
    cli.add_argument("-w", "--workspace", help="工作区目录，常规默认 .inkproof，演示默认 .inkproof-demo")
    cli.add_argument("--round", help="校验评审轮次，防止用错工作区")
    sub = cli.add_subparsers(dest="cmd", required=True)
    channel.register(sub)
    init = sub.add_parser("init", help="兼容文档模式，从 DOCX、Markdown 或 LaTeX 建立一轮评审")
    init.add_argument("source", type=Path)
    init.add_argument("--reviews", help="可选的首批 JSON 意见，version 应为 1")
    for command, title in [("demo", "启动独立演示"), ("serve", "打开已有工作区")]:
        web = sub.add_parser(command, help=title)
        web.add_argument("--port", type=int, default=8787)
        group = web.add_mutually_exclusive_group()
        group.add_argument("--lan", action="store_true", help="允许可信局域网内的手机访问")
        group.add_argument("--host", default="127.0.0.1", help="指定本机监听地址")
        web.add_argument("--qr", action="store_true", help="在终端显示访问二维码")
        web.add_argument("--pair", action="store_true", help="使用 HTTPS 一次配对，记住当前浏览器 90 天")
        web.add_argument("--cert", type=Path, help="已有的 HTTPS 证书链 PEM，启用配对模式")
        web.add_argument("--key", type=Path, help="与 --cert 对应的私钥文件")
        if command == "serve":
            group.add_argument(
                "--remote", action="store_true", help="仅为中转通道开启专用 Tailscale Funnel"
            )
            web.add_argument(
                "--remote-page", action="store_true", help="在本机私有目录显示授权入口及配对二维码"
            )
            web.add_argument(
                "--codex", action="store_true", help="仅兼容文档模式，另启本机 Codex CLI 评审和试改"
            )
            web.add_argument(
                "--desktop-controls",
                action="store_true",
                help="允许在手机上切换 Windows 桌面端原会话的模型和推理强度（仅中转模式）",
            )
    pair = sub.add_parser("pair", help="为运行中的 HTTPS 服务生成新的单次配对链接")
    site = pair.add_mutually_exclusive_group(required=True)
    site.add_argument("--host", help="与 HTTPS 服务相同的地址")
    site.add_argument("--remote", action="store_true", help="为正在运行的远程入口签发单次配对码")
    pair.add_argument("--port", type=int, default=8787)
    pair.add_argument("--qr", action="store_true", help="在终端显示配对二维码")
    sub.add_parser("devices", help="列出工作区已配对的设备和到期时间")
    sub.add_parser("stop-remote", help="关闭本轮已就绪的远程入口，保留局域网服务和配对记录")
    revoke = sub.add_parser("revoke", help="撤销设备，立即停止其后续访问")
    revoke.add_argument("device", help="设备 ID，或 all 撤销所有设备和待用的配对码")
    ctx = sub.add_parser("context", help="将待试改任务输出为 JSON")
    ctx.add_argument("--full", action="store_true", help="同时输出原稿各段（未导入评审时默认开启）")
    for cmd, title in [("reviews", "追加评审意见"), ("propose", "导入 AI 的试改候选")]:
        sub.add_parser(cmd, help=title).add_argument("file", help="JSON 文件路径，- 表示标准输入")
    sub.add_parser("status", help="查看评审状态 JSON")
    sub.add_parser("tasks", help="在电脑上查看本轮最近 20 次已结束的 Codex 直连任务")
    sub.add_parser("prompt", help="打印下一步可交给 Codex 的指令")
    sub.add_parser("report", help="输出 Markdown 审阅记录").add_argument("output", nargs="?", type=Path)
    sub.add_parser("export", help="另存已接受的修改，不覆盖已有文件").add_argument("output", type=Path)
    return cli


def run(args):
    folder = args.workspace or (".inkproof-demo" if args.cmd == "demo" else ".inkproof")
    desk = Workspace(folder, args.round)
    cmd = args.cmd
    if cmd == "guide":
        print(channel.GUIDE)
        return
    if cmd == "relay":
        return channel.run(desk, args, _packet)
    if cmd == "stop-remote":
        from .remote import stop_remote

        return stop_remote(desk)
    if cmd == "init":
        from . import engine

        source = args.source
        data = read_source(source)
        reviews = []
        if args.reviews:
            packet = _packet(args.reviews)
            if (
                type(packet.get("version")) is not int
                or packet["version"] != 1
                or "reviews" not in packet
            ):
                raise ValueError("初始意见须包含 version 1 和 reviews 列表")
            reviews = packet["reviews"]
        state = engine.create(source.name, data, reviews)
        desk.init(state, data, source)
        print(f"已建立工作区 {folder}，导入 {len(reviews)} 条意见。")
        return
    if cmd in ("demo", "serve"):
        remote = cmd == "serve" and args.remote
        if remote and (args.cert or args.key or args.pair or args.codex or args.port != 8787):
            raise ValueError("--remote 自行配置 HTTPS 和配对，仅适用于中转通道，请去掉其他服务选项")
        if cmd == "serve" and args.remote_page and not remote:
            raise ValueError("--remote-page 只能与 --remote 同时使用")
        if cmd == "demo":
            from .demo import demo

            if not desk.file.exists():
                desk.init(*demo())
            if not desk.read()[0].get("demo"):
                raise ValueError("演示不能使用真实论文的工作区")
        if not 0 <= args.port <= 65535:
            raise ValueError("端口须为 0 到 65535")
        host = "0.0.0.0" if args.lan else args.host
        desktop = None
        if cmd == "serve" and args.desktop_controls:
            state, _ = desk.read()
            check_desktop_access(state.get("mode") == "relay", args.codex, host, args.pair or args.cert)
            if (args.cert is None) != (args.key is None):
                raise ValueError("请同时指定 --cert 和 --key")
            from .desktop import DesktopControls

            # Keep the original round even if a folder is replaced during startup.
            desk.expected = state["round"]
            desktop = DesktopControls.bind()
            print("已启用桌面控制。获授权的设备可以更改原会话的模型和推理强度，可能增加额度消耗。")
        if remote:
            from .remote import serve_remote

            return serve_remote(desk, qr=args.qr, page=args.remote_page, desktop=desktop)
        serve(
            desk,
            host,
            args.port,
            args.qr,
            codex=cmd == "serve" and args.codex,
            pair=args.pair,
            cert=args.cert,
            key=args.key,
            desktop=desktop,
        )
        return
    if cmd in ("pair", "devices", "revoke"):
        if cmd == "pair" and args.remote:
            from .remote import pair_remote

            if args.port != 8787:
                raise ValueError("远程地址使用 Funnel 提供的端口")
            return pair_remote(desk, args.qr)
        if not desk.file.is_file() or not (desk.root / ACCESS_DIR / "pairing.sqlite3").is_file():
            raise ValueError("此工作区还没有开启过 HTTPS 配对，请先运行 serve --pair")
        # Keep revocation available even when the original manuscript is offline.
        if args.round or cmd == "pair":
            desk.read()
        pairing = Pairing(desk.root)
        if cmd == "pair":
            if not 1 <= args.port <= 65535:
                raise ValueError("请使用 HTTPS 服务实际监听的端口")
            link = secure_origin(args.host, args.port) + "/"
            print("固定首页", link)
            show_invite(pairing, link, args.qr)
        elif cmd == "devices":
            rows = pairing.devices()
            if not rows:
                print("暂无已配对设备")
            for row in rows:
                expires = datetime.fromtimestamp(row["expires"]).strftime("%Y-%m-%d %H:%M")
                print(row["id"], row["label"], "到期时间", expires)
        elif pairing.revoke(args.device):
            print("已撤销全部设备及待用配对码" if args.device == "all" else "已撤销设备 " + args.device)
        else:
            raise ValueError("没有匹配的设备或配对码")
        return
    if cmd != "tasks" and desk.read()[0].get("mode") == "relay":
        return channel.run(desk, args, _packet)
    if cmd in ("send", "ack", "inbox"):
        raise ValueError("这是文档工作区。请用 -w 指定其他目录运行 inkproof relay")
    from . import engine

    if cmd in ("reviews", "propose"):
        packet = _packet(args.file)
        old, _ = desk.read()
        if old["demo"]:
            raise ValueError("演示工作区只支持预置试改")
        state = desk.update(engine.add_reviews if cmd == "reviews" else engine.propose, packet)
        rejected = len(state["extras"]) - len(old["extras"])
        print(f"v{state['version']} · 共 {len(state['items'])} 条意见 · 本次隔离 {rejected} 处")
        for item in state["extras"][len(old["extras"]) :]:
            print(item["id"], item["reason"])
        return
    if cmd == "tasks":
        if args.round:
            desk.read()
        rows = desk.recent_activity()
        if not rows:
            print("本轮暂无已结束的 Codex 直连任务")
        for row in rows:
            ended = datetime.fromisoformat(row["ended"]).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            name = "评审" if row["kind"] == "review" else "试改"
            detail = (
                f"已完成　新增 {row['added']} 条　跳过 {row['skipped']} 条　隔离 {row['excluded']} 处"
                if row["status"] == "done"
                else "未完成，未导入结果"
            )
            print(f"{ended}　v{row['version']}　{name}　{detail}")
        return
    state, data = desk.read()
    if cmd in ("context", "status"):
        obj = engine.context(state, data, args.full) if cmd == "context" else desk.present(state)
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    elif cmd == "prompt":
        print(desk.present(state)["prompt"])
    elif cmd in ("report", "export"):
        if cmd == "report" and not args.output:
            print(engine.report(state))
            return
        if cmd == "export" and args.output.suffix.lower() != Path(state["name"]).suffix.lower():
            raise ValueError("请使用与原稿一致的文件扩展名")
        if cmd == "report" and args.output.suffix.lower() != ".md":
            raise ValueError("记录请使用 .md 扩展名")
        result = engine.export(state, data) if cmd == "export" else engine.report(state).encode()
        with args.output.open("xb") as dest:
            dest.write(result)
        print(f"已另存 {args.output}")


def main(argv=None):
    if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        run(parser().parse_args(argv))
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, sqlite3.Error, RecursionError) as exc:
        print(f"InkProof · {exc}", file=sys.stderr)
        return 1
    return 0
