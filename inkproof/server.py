"""Single-user review UI. Codex jobs require explicit opt-in at server startup."""

from __future__ import annotations

import hmac
import json
import re
import secrets
import socket
import sqlite3
import ssl
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from . import relay
from .errors import Conflict
from .pairing import SESSION_SECONDS, Pairing
from .store import Workspace

STATIC = Path(__file__).parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/server-text.js": ("server-text.js", "text/javascript; charset=utf-8"),
    "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/relay.js": ("relay.js", "text/javascript; charset=utf-8"),
    "/relay.css": ("relay.css", "text/css; charset=utf-8"),
}
MIME = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".tex": "application/x-tex",
    ".latex": "application/x-tex",
}
MAX_JSON = 32 * 1024


def unique_fields(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("JSON 对象包含重复字段")
    return obj


def secure_origin(host, port):
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", host) or host == "0.0.0.0":
        raise ValueError("请指定浏览器实际访问的 IP 地址或主机名")
    return "https://" + host.lower() + (f":{port}" if port != 443 else "")


def funnel_origin(origin):
    """Accept the canonical HTTPS site name only. Never infer it from forwarded headers."""
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if not isinstance(origin, str) or not re.fullmatch(
        rf"https://{label}\.{label}\.ts\.net(?::(?:8443|10000))?", origin
    ):
        raise ValueError("需要有效的 Tailscale Funnel HTTPS 地址，不含路径或查询参数")
    return origin


def check_desktop_access(relay_mode, codex, host, secure):
    if not relay_mode or codex:
        raise ValueError("--desktop-controls 仅支持中转通道，不能与 --codex 合用")
    if host != "127.0.0.1" and not secure:
        raise ValueError("手机控制桌面设置需要 HTTPS 配对，请加 --pair")


class ReviewServer(ThreadingHTTPServer):
    def __init__(
        self,
        workspace: Workspace,
        host="127.0.0.1",
        port=8787,
        *,
        codex=False,
        runner=None,
        tls=None,
        remote_origin=None,
        desktop=None,
    ):
        self.workspace = workspace
        self.bridge_key = None
        state, _ = workspace.read()
        self.relay = state.get("mode") == "relay"
        self.desktop = desktop
        if desktop is not None:
            check_desktop_access(self.relay, codex, host, tls is not None)
            self.desktop_round = state["round"]
        if self.relay and codex:
            raise ValueError("中转模式由原工作区收发消息，请去掉 --codex")
        self.tls = None
        self.pairing = None
        if remote_origin is not None:
            if host != "127.0.0.1" or not self.relay or tls is not None or codex:
                raise ValueError("远程入口仅允许绑定本机回环地址的消息中转模式")
            self.origin = funnel_origin(remote_origin)
            self.pairing = Pairing(workspace.root, remote_origin=self.origin)
        elif tls is not None:
            secure_origin(host, port)
            self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.tls.minimum_version = ssl.TLSVersion.TLSv1_2
            self.tls.load_cert_chain(*tls)
            self.pairing = Pairing(workspace.root)
        self.jobs = None
        if not self.relay:
            from .automation import CodexJobs

            self.jobs = CodexJobs(workspace, codex, runner)
        self.token = None if self.pairing else secrets.token_urlsafe(32)
        super().__init__((host, port), Handler)
        if self.pairing:
            if remote_origin is None:
                self.origin = secure_origin(host, self.server_port)
            self.cookie = "__Host-inkproof-" + state["round"]

    def finish_request(self, request, client_address):
        # Negotiate TLS on the worker thread. A phone's speculative connection
        # must not block the accept loop while waiting to start a handshake.
        if not self.tls:
            return super().finish_request(request, client_address)
        request.settimeout(Handler.timeout)
        try:
            with self.tls.wrap_socket(request, server_side=True) as secure:
                super().finish_request(secure, client_address)
        except (ssl.SSLError, ConnectionError, TimeoutError):
            pass

    def server_close(self):
        if self.jobs:
            self.jobs.close()
        super().server_close()

    def link(self, host=None):
        if self.pairing:
            return self.origin + "/"
        return f"http://{host or self.server_address[0]}:{self.server_port}/#token={self.token}"


class Handler(BaseHTTPRequestHandler):
    server: ReviewServer
    timeout = 12

    def log_message(self, *args):
        # Request paths, credentials and source text must never appear in logs.
        pass

    def reply(
        self, status, content, mime="application/json; charset=utf-8", download=None, *, session=None
    ):
        if not isinstance(content, bytes):
            content = json.dumps(content, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if session:
            self.send_header(
                "Set-Cookie",
                f"{self.server.cookie}={session}; Path=/; Max-Age={SESSION_SECONDS}; Secure; HttpOnly; SameSite=Lax",
            )
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'none'; "
            "object-src 'none'; frame-ancestors 'none'; form-action 'none'; img-src 'self' data:",
        )
        if download:
            self.send_header(
                "Content-Disposition", "attachment; filename*=UTF-8''" + quote(download, safe="")
            )
        self.end_headers()
        self.wfile.write(content)

    def paired(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return False
        item = cookie.get(self.server.cookie)
        return bool(item and self.server.pairing.valid(item.value))

    def dispatch(self):
        if self.server.bridge_key is not None:
            markers = self.headers.get_all("X-InkProof-Bridge")
            if (
                not markers
                or len(markers) != 1
                or not hmac.compare_digest(self.server.bridge_key, markers[0].encode("latin-1"))
            ):
                return self.reply(403, {"error": "请使用已配置的远程入口"})
        url = urlsplit(self.path)
        route = url.path
        pairing = self.server.pairing
        if pairing and self.headers.get_all("Host") != [urlsplit(self.server.origin).netloc]:
            return self.reply(403, {"error": "请使用配对时的地址"})
        if pairing and re.fullmatch(r"/pair/[a-zA-Z0-9_-]{1,128}/?", route):
            route = "/"
        if self.command == "GET" and route in FILES:
            name, mime = FILES[route]
            return self.reply(200, (STATIC / name).read_bytes(), mime)
        if not route.startswith("/api/"):
            return self.reply(404, {"error": "没有该页面"})
        if self.command == "GET" and route == "/api/session":
            if not pairing:
                return self.reply(200, {"pairing": False})
            return self.reply(200, {"pairing": True, "authenticated": self.paired()})
        body = b""
        if self.command == "POST":
            length = int(self.headers.get("Content-Length", "0"))
            # A close with unread bytes can reset a Windows socket before the
            # client sees 401/413. Drain small rejected requests, never unbounded input.
            limit = 128 * 1024 if self.server.relay and route == "/api/action" else MAX_JSON
            if 0 < length <= 2 * limit and not self.headers.get("Transfer-Encoding"):
                body = self.rfile.read(length)
            if len(body) != length or not 0 < length <= limit:
                return self.reply(413, {"error": "请求过长或没有内容"})
        if pairing:
            if self.command == "POST":
                if self.headers.get_all("Origin") != [self.server.origin]:
                    return self.reply(403, {"error": "请从本机配对页面提交"})
                if self.headers.get_content_type() != "application/json":
                    return self.reply(415, {"error": "请提交 JSON"})
                if route == "/api/pair":
                    obj = json.loads(body.decode())
                    if not isinstance(obj, dict):
                        return self.reply(400, {"error": "配对信息格式错误"})
                    secret = pairing.redeem(obj.get("code"), obj.get("label", ""))
                    if not secret:
                        return self.reply(401, {"error": "配对码已用过、已过期或无效，请重新扫码。"})
                    return self.reply(200, {"ok": True}, session=secret)
            if not self.paired():
                return self.reply(401, {"error": "此浏览器尚未配对或授权已失效，请重新扫码。"})
        else:
            provided = self.headers.get("Authorization", "").encode("latin-1")
            if not hmac.compare_digest(provided, f"Bearer {self.server.token}".encode()):
                return self.reply(401, {"error": "请使用本次启动时显示的完整链接或访问码"})
        desk = self.server.workspace
        if self.server.relay:
            return self.relay_request(desk, route, url.query, body)
        from . import engine

        jobs = self.server.jobs
        if self.command == "GET" and route == "/api/codex":
            return self.reply(200, jobs.status())
        if self.command == "POST" and route in ("/api/action", "/api/codex"):
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "请提交 JSON"})
            payload = json.loads(body.decode())
            if route == "/api/codex":
                if not jobs.status()["enabled"]:
                    return self.reply(403, {"error": "此工作区未开启 Codex 直连"})
                return self.reply(202, jobs.start(payload))
            return self.reply(200, jobs.act(payload))
        if self.command == "GET" and route == "/api/history":
            params = parse_qs(url.query, max_num_fields=4, keep_blank_values=True)
            if params.keys() - {"version", "offset", "id"} or any(len(v) != 1 for v in params.values()):
                raise ValueError("记录查询参数重复或无效")
            version = params.get("version", [""])[0]
            offset = params.get("offset", ["0"])[0]
            if not re.fullmatch(r"[0-9]{1,19}", version):
                raise ValueError("请指定要查看的版本")
            if not re.fullmatch(r"[0-9]{1,19}", offset):
                raise ValueError("记录偏移量应为非负整数")
            state, _ = desk.read(int(version))
            return self.reply(200, engine.history(state, int(offset), params.get("id", [None])[0]))
        if self.command == "GET" and route in ("/api/state", "/api/export", "/api/report"):
            params = parse_qs(url.query, max_num_fields=4, keep_blank_values=True)
            version = int(params["version"][0]) if "version" in params else None
            if route == "/api/state":
                return self.reply(200, jobs.state(version))
            s, data = desk.read(version)
            if route == "/api/report":
                return self.reply(
                    200,
                    engine.report(s).encode(),
                    "text/markdown; charset=utf-8",
                    Path(s["name"]).stem + "-review.md",
                )
            if version is None:
                raise ValueError("请指定要导出的版本")
            filename = engine.public(s)["exportName"]
            kind = MIME.get(Path(filename).suffix.lower(), "text/markdown; charset=utf-8")
            return self.reply(200, engine.export(s, data), kind, filename)
        return self.reply(404, {"error": "没有该操作"})

    def relay_request(self, desk, route, query, body):
        # Phone clients cannot submit agent messages, advance receipts or start an AI job.
        desktop = self.server.desktop
        if desktop is not None and self.command == "POST" and route == "/api/desktop":
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "请提交 JSON"})
            if query:
                raise ValueError("桌面设置不接受查询参数")
            payload = json.loads(body.decode(), object_pairs_hook=unique_fields)
            if not isinstance(payload, dict) or not isinstance(payload.get("round"), str):
                raise ValueError("请提供本轮编号")
            state, _ = desk.read()
            if (
                state.get("mode") != "relay"
                or state["round"] != self.server.desktop_round
                or payload.pop("round") != state["round"]
            ):
                raise Conflict("中转通道已更换，请在电脑上重新绑定原会话")
            return self.reply(200, desktop.handle(payload))
        if self.command == "POST" and route == "/api/action":
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "请提交 JSON"})
            state = desk.update(relay.reply, json.loads(body.decode()))
            return self.reply(200, relay.public(state))
        if self.command == "GET" and route in ("/api/state", "/api/report"):
            params = parse_qs(query, max_num_fields=2)
            version = int(params["version"][0]) if "version" in params else None
            state, _ = desk.read(version)
            if route == "/api/report":
                return self.reply(
                    200, relay.report(state).encode(), "text/markdown; charset=utf-8", "inkproof.md"
                )
            if params.get("since") == [str(state["version"])]:
                return self.reply(
                    200, {"unchanged": True, "round": state["round"], "version": state["version"]}
                )
            view = relay.public(state)
            if desktop is not None and state["round"] == self.server.desktop_round:
                view["desktopControls"] = True
            return self.reply(200, view)
        return self.reply(404, {"error": "中转模式仅支持查看记录和提交反馈"})

    def do_GET(self):
        try:
            self.dispatch()
        except Conflict as exc:
            self.reply(409, {"error": str(exc)})
        except (json.JSONDecodeError, RecursionError, UnicodeError):
            self.reply(400, {"error": "无法解析 JSON"})
        except ValueError as exc:
            self.reply(400, {"error": str(exc)})
        except (ConnectionError, TimeoutError):
            pass
        except (OSError, sqlite3.Error):
            self.reply(500, {"error": "无法读取或保存工作区，请检查本机文件与权限"})

    do_POST = do_GET


def addresses():
    return sorted(
        {
            address
            for address in socket.gethostbyname_ex(socket.gethostname())[2]
            if IPv4Address(address).is_private
            and not IPv4Address(address).is_loopback
            and not IPv4Address(address).is_link_local
        }
    )


def show_invite(pairing, link, qr):
    url = link + "pair/" + pairing.issue()
    print(f"首次配对（{pairing.invite_seconds // 60} 分钟内仅可用一次，请勿转发）")
    print(url)
    if qr:
        import segno

        segno.make(url, micro=False).terminal(compact=True, border=2)


def serve(desk, host, port, qr, codex=False, *, pair=False, cert=None, key=None, desktop=None):
    if desk.read()[0].get("mode") == "relay" and codex:
        raise ValueError("中转模式由原工作区收发消息，请去掉 --codex")
    tls = None
    if (cert is None) != (key is None):
        raise ValueError("请同时指定 --cert 和 --key")
    if pair or cert:
        if host == "0.0.0.0":
            choices = addresses()
            if len(choices) != 1:
                raise ValueError("请用 --host 指定手机可访问的电脑 IPv4 地址")
            host = choices[0]
        if not cert:
            from .tls import fingerprint, local_certificate

            cert, key, ca = local_certificate(desk.root, host)
            print("首次使用请通过可信渠道传输并核验本地 CA 公共证书，切勿传输私钥。")
            print(ca)
            print("SHA-256", fingerprint(ca))
        tls = (cert, key)
    with ReviewServer(desk, host, port, codex=codex, tls=tls, desktop=desktop) as httpd:
        if httpd.pairing:
            if httpd.jobs and httpd.jobs.status()["enabled"]:
                print("已开启 Codex 直连，配对设备可以使用本机 Codex 账号和额度。")
            print("配对后请收藏此固定地址，用同一浏览器打开。")
            print(httpd.link())
            if qr:
                show_invite(httpd.pairing, httpd.link(), True)
            else:
                print("需要新设备配对时，另开终端使用 pair --host 和相同的端口生成一次性链接。")
            print("在本机用 devices 查看设备，用 revoke 撤销。Ctrl+C 停止服务。", flush=True)
            return httpd.serve_forever()
        if httpd.jobs and httpd.jobs.status()["enabled"]:
            print("Codex 直连已开启。持有链接的人可以发起评审和试改，使用本机 Codex 登录与额度。")
        network = host != "127.0.0.1"
        if network:
            print("仅限可信网络。HTTP 未加密。持有链接的人可以读取内容并提交反馈。")
        hosts = ["127.0.0.1", *addresses()] if host == "0.0.0.0" else [host]
        for addr in hosts:
            print(httpd.link(addr))
        if qr:
            import segno

            segno.make(httpd.link(hosts[-1]), micro=False).terminal(compact=True, border=2)
        print("请妥善保管链接。Ctrl+C 停止服务，重启后旧链接失效。", flush=True)
        httpd.serve_forever()
