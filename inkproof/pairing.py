"""One-use pairing invitations and fixed-lifetime, revocable browser sessions."""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

INVITE_SECONDS = 60 * 60
REMOTE_INVITE_SECONDS = 10 * 60
SESSION_SECONDS = 90 * 24 * 60 * 60
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_DEVICE = re.compile(r"[0-9a-f]{12}")
ACCESS_DIR = ".inkproof-access"


def access_folder(root: Path) -> Path:
    """Protect keys even in old workspaces with their own Git ignore rules."""
    folder = Path(root).resolve() / ACCESS_DIR
    if folder.is_symlink():
        raise ValueError("配对目录不能是符号链接")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    ignore = folder / ".gitignore"
    try:
        with ignore.open("x", encoding="ascii") as output:
            output.write("*\n")
    except FileExistsError:
        if ignore.is_symlink() or ignore.read_bytes().strip() != b"*":
            raise ValueError("请确认配对目录已完整排除在 Git 之外") from None
    return folder


def _digest(value: str, purpose: bytes) -> bytes | None:
    if not isinstance(value, str) or not _TOKEN.fullmatch(value):
        return None
    # Credentials have 256 bits of randomness. Neither table stores the bearer secret.
    return hashlib.sha256(purpose + b"\0" + value.encode("ascii")).digest()


def _label(value: str) -> str:
    text = "".join(c for c in value if c.isprintable() or c.isspace())
    return " ".join(text.split())[:32].strip() or "已配对设备"


def _prune(db, now):
    db.execute("DELETE FROM invites WHERE expires <= ?", (now,))
    db.execute("DELETE FROM devices WHERE expires <= ?", (now,))


class Pairing:
    """Each operation uses its own connection, shared by server and local CLI via SQLite."""

    def __init__(self, root: Path, *, remote_origin: str | None = None):
        # Reuse the revocation registry but never accept a LAN credential on a
        # public hostname (or a remote credential on another hostname).
        self._scope = b"remote:" + remote_origin.encode("ascii") + b"\0" if remote_origin else b""
        self.invite_seconds = REMOTE_INVITE_SECONDS if remote_origin else INVITE_SECONDS
        self.file = access_folder(root) / "pairing.sqlite3"
        try:
            self.file.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            if self.file.is_symlink() or not self.file.is_file():
                raise ValueError("配对数据文件路径异常") from None
        with self._db(write=True) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS invites (digest BLOB PRIMARY KEY, expires INTEGER NOT NULL)"
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY,
                    digest BLOB NOT NULL UNIQUE,
                    label TEXT NOT NULL,
                    created INTEGER NOT NULL,
                    expires INTEGER NOT NULL
                )"""
            )
            _prune(db, int(time.time()))

    @contextmanager
    def _db(self, *, write=False):
        with closing(sqlite3.connect(self.file.as_uri() + "?mode=rw", uri=True, timeout=8)) as db, db:
            if write:
                # Acquire the writer lock before reading the clock. Redemption,
                # revocation and a concurrent CLI process must agree on order.
                db.execute("BEGIN IMMEDIATE")
            yield db

    def issue(self) -> str:
        """Create an invitation without invalidating other outstanding codes."""
        code = secrets.token_urlsafe(32)
        with self._db(write=True) as db:
            now = int(time.time())
            _prune(db, now)
            db.execute(
                "INSERT INTO invites (digest, expires) VALUES (?, ?)",
                (_digest(code, self._scope + b"invite"), now + self.invite_seconds),
            )
        return code

    def redeem(self, code: str, label: str) -> str | None:
        digest = _digest(code, self._scope + b"invite")
        if digest is None or not isinstance(label, str):
            return None
        name = _label(label)
        with self._db(write=True) as db:
            now = int(time.time())
            consumed = db.execute("DELETE FROM invites WHERE digest = ? AND expires > ?", (digest, now))
            if consumed.rowcount != 1:
                return None
            # A failed insert rolls back consumption of this invitation too.
            secret = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO devices (id, digest, label, created, expires) VALUES (?, ?, ?, ?, ?)",
                (
                    secrets.token_hex(6),
                    _digest(secret, self._scope + b"session"),
                    name,
                    now,
                    now + SESSION_SECONDS,
                ),
            )
            _prune(db, now)
        return secret

    def valid(self, secret: str) -> bool:
        """Check current authorization without extending the original expiry."""
        digest = _digest(secret, self._scope + b"session")
        if digest is None:
            return False
        with self._db() as db:
            row = db.execute("SELECT expires FROM devices WHERE digest = ?", (digest,)).fetchone()
        return row is not None and row[0] > int(time.time())

    def devices(self) -> list[dict]:
        with self._db() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT id, label, created, expires FROM devices WHERE expires > ? ORDER BY created, rowid",
                (int(time.time()),),
            )
            return [dict(row) for row in rows]

    def revoke(self, device_id: str) -> bool:
        """Return whether a record was deleted. 'all' also invalidates pending invitations."""
        if not isinstance(device_id, str) or (device_id != "all" and not _DEVICE.fullmatch(device_id)):
            return False
        with self._db(write=True) as db:
            if device_id == "all":
                invites = db.execute("DELETE FROM invites").rowcount
                devices = db.execute("DELETE FROM devices").rowcount
                return invites + devices > 0
            return db.execute("DELETE FROM devices WHERE id = ?", (device_id,)).rowcount > 0
