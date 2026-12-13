"""Single-user review UI. Codex jobs require explicit opt-in at server startup."""

from __future__ import annotations

import hmac
import json
import secrets
import socket
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from . import engine
from .automation import CodexJobs
from .store import Workspace

STATIC = Path(__file__).parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
MIME = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".tex": "application/x-tex",
    ".latex": "application/x-tex",
}
MAX_JSON = 32 * 1024


class ReviewServer(ThreadingHTTPServer):
    def __init__(self, workspace: Workspace, host="127.0.0.1", port=8787, *, codex=False, runner=None):
        self.workspace = workspace
        self.jobs = CodexJobs(workspace, codex, runner)
        self.token = secrets.token_urlsafe(32)
        super().__init__((host, port), Handler)

    def server_close(self):
        self.jobs.close()
        super().server_close()

    def link(self, host=None):
        return f"http://{host or self.server_address[0]}:{self.server_port}/#token={self.token}"


class Handler(BaseHTTPRequestHandler):
    server: ReviewServer
    timeout = 12

    def log_message(self, *args):
        # Request paths, credentials and source text must never appear in logs.
        pass

    def reply(self, status, content, mime="application/json; charset=utf-8", download=None):
        if not isinstance(content, bytes):
            content = json.dumps(content, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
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

    def dispatch(self):
        url = urlsplit(self.path)
        route = url.path
        if self.command == "GET" and route in FILES:
            name, mime = FILES[route]
            return self.reply(200, (STATIC / name).read_bytes(), mime)
        if not route.startswith("/api/"):
            return self.reply(404, {"error": "没有该页面"})
        body = b""
        if self.command == "POST":
            length = int(self.headers.get("Content-Length", "0"))
            # A close with unread bytes can reset a Windows socket before the
            # client sees 401/413. Drain small rejected requests, never unbounded input.
            if 0 < length <= 2 * MAX_JSON and not self.headers.get("Transfer-Encoding"):
                body = self.rfile.read(length)
            if len(body) != length or not 0 < length <= MAX_JSON:
                return self.reply(413, {"error": "请求过长或没有内容"})
        provided = self.headers.get("Authorization", "").encode("latin-1")
        if not hmac.compare_digest(provided, f"Bearer {self.server.token}".encode()):
            return self.reply(401, {"error": "请使用本次启动时显示的完整链接或访问码"})
        desk = self.server.workspace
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

    def do_GET(self):
        try:
            self.dispatch()
        except engine.Conflict as exc:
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


def serve(desk, host, port, qr, codex=False):
    desk.read()
    with ReviewServer(desk, host, port, codex=codex) as httpd:
        if httpd.jobs.status()["enabled"]:
            print("Codex 直连已开启。持有链接的人可以发起评审和试改，使用本机 Codex 登录与额度。")
        network = host != "127.0.0.1"
        if network:
            print("仅限可信网络。HTTP 未加密。持有链接的人可以更改决定、查看评审和下载完整修订稿。")
        hosts = ["127.0.0.1", *addresses()] if host == "0.0.0.0" else [host]
        for addr in hosts:
            print(httpd.link(addr))
        if qr:
            import segno

            segno.make(httpd.link(hosts[-1]), micro=False).terminal(compact=True, border=2)
        print("请妥善保管链接。Ctrl+C 停止服务，重启后旧链接失效。", flush=True)
        httpd.serve_forever()
