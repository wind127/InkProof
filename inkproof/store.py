"""One transactional SQLite record per review round, shared by CLI and web clients."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .errors import Conflict

MAX_DOC = 40 * 1024 * 1024
ACTIVITY_LIMIT = 20
_ACTIVITY_FIELDS = "kind, status, started, ended, batches, version, added, skipped, excluded"


def read_source(path: Path):
    with path.open("rb") as f:
        data = f.read(MAX_DOC + 1)
    if len(data) > MAX_DOC:
        raise ValueError("单份原稿上限为 40 MiB")
    return data


def _encode(state):
    return json.dumps(state, ensure_ascii=False, separators=(",", ":"))


class Workspace:
    def __init__(self, folder, expected=None):
        self.root = Path(folder).resolve()
        self.file = self.root / "inkproof.sqlite3"
        self.expected = expected

    def init(self, state, data, source=None):
        fresh = not self.root.exists()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.file.exists():
            raise ValueError("工作区已经存在，请使用 serve 继续，或用 -w 指定新目录")
        with closing(sqlite3.connect(self.file)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE desk (record TEXT NOT NULL, source TEXT, sample BLOB)")
            db.execute(
                "INSERT INTO desk VALUES (?,?,?)",
                (
                    _encode(state | {"round": secrets.token_hex(8)}),
                    str(Path(source).resolve()) if source else None,
                    data if not source else None,
                ),
            )
        # The database contains unpublished text. Do not create tracked files here.
        ignore = self.root / ".gitignore"
        if not ignore.exists():
            try:
                with ignore.open("x", encoding="utf-8") as f:
                    f.write("*\n" if fresh else "/inkproof.sqlite3*\n")
            except FileExistsError:
                pass

    def _connect(self, timeout=8):
        if not self.file.is_file():
            raise ValueError("没有找到工作区，请先运行 inkproof relay、init 或 demo")
        return sqlite3.connect(self.file.as_uri() + "?mode=rw", uri=True, timeout=timeout)

    def recent_activity(self):
        """Read completed tasks only. Older workspaces have no table until the first write."""
        with closing(self._connect(timeout=0.2)) as db:
            db.row_factory = sqlite3.Row
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='codex_activity'").fetchone():
                return []
            rows = db.execute(
                f"SELECT {_ACTIVITY_FIELDS} FROM codex_activity ORDER BY rowid DESC LIMIT ?",
                (ACTIVITY_LIMIT,),
            )
            return [dict(row) for row in rows]

    def record_activity(self, round_id, summary):
        """Keep summaries separate from the versioned review and never store model text."""
        with closing(self._connect(timeout=0.5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT record FROM desk").fetchone()
            if not current or json.loads(current[0]).get("round") != round_id:
                return
            db.execute(
                """CREATE TABLE IF NOT EXISTS codex_activity (
                    kind TEXT NOT NULL CHECK(kind IN ('review','revise')),
                    status TEXT NOT NULL CHECK(status IN ('done','failed')),
                    started TEXT NOT NULL, ended TEXT NOT NULL, batches INTEGER NOT NULL,
                    version INTEGER NOT NULL, added INTEGER NOT NULL,
                    skipped INTEGER NOT NULL, excluded INTEGER NOT NULL
                )"""
            )
            db.execute(
                f"INSERT INTO codex_activity ({_ACTIVITY_FIELDS}) "
                "VALUES (:kind, :status, :started, :ended, :batches, :version, :added, :skipped, :excluded)",
                summary,
            )
            db.execute(
                "DELETE FROM codex_activity WHERE rowid NOT IN "
                "(SELECT rowid FROM codex_activity ORDER BY rowid DESC LIMIT ?)",
                (ACTIVITY_LIMIT,),
            )

    def _read(self, db):
        row = db.execute("SELECT record,source,sample FROM desk").fetchone()
        if not row:
            raise ValueError("工作区尚未初始化")
        state = json.loads(row[0])
        if self.expected and state["round"] != self.expected:
            raise Conflict("工作区与指定的评审轮次不匹配，已取消操作")
        if state.get("mode") == "relay":
            return state, None
        try:
            data = read_source(Path(row[1])) if row[1] else row[2]
        except OSError as exc:
            raise Conflict("找不到原稿，请恢复原路径或新建工作区") from exc
        if hashlib.sha256(data).hexdigest() != state["sha256"]:
            raise Conflict("原稿已变动，已暂停操作。请恢复原稿或为新版本另开工作区。")
        return state, data

    def present(self, state):
        if state.get("mode") == "relay":
            from .relay import public

            return public(state)
        from .engine import public

        view = public(state)
        if "inkproof context" not in view["prompt"]:
            return view
        name = self.root.name
        if re.fullmatch(r"[\w. ][\w. -]*", name):
            start = "在本轮工作区的上级目录执行。"
            start_en = "Run from the parent directory of this workspace."
            folder = f'"{name}"'
        else:
            start = "请在本轮工作区（含 inkproof.sqlite3 的目录）内执行。"
            start_en = "Run inside this workspace (the directory containing inkproof.sqlite3)."
            folder = "."
        prefix = f"inkproof -w {folder} --round {state['round']} "
        view["prompt"] = (
            view["prompt"]
            .replace("在当前论文的 InkProof 工作区执行。", start)
            .replace("inkproof ", prefix)
        )
        view["promptEn"] = (
            view["promptEn"]
            .replace("Run in the current InkProof workspace.", start_en)
            .replace("inkproof ", prefix)
        )
        return view

    def read(self, version=None):
        with closing(self._connect()) as db:
            state, data = self._read(db)
        if version is not None and state["version"] != version:
            raise Conflict("工作区已有更新，请刷新后再导出")
        return state, data

    def wait_for_feedback(self, after, timeout):
        """Wait in the calling agent. Check SQLite's change counter without holding a write lock."""
        from . import relay

        if not 0 <= timeout <= 3600:
            raise ValueError("等待时间须为 0 至 3600 秒")
        deadline = time.monotonic() + timeout
        with closing(self._connect()) as db:
            seen = None
            while True:
                counter = db.execute("PRAGMA data_version").fetchone()[0]
                if counter != seen:
                    state, _ = self._read(db)
                    result = relay.inbox(state, after)
                    if result["messages"]:
                        return result
                    seen = counter
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return result
                time.sleep(min(remaining, 0.5))

    def update(self, operation, packet):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            state, data = self._read(db)
            new = operation(state, data, packet)
            db.execute("UPDATE desk SET record=?", (_encode(new),))
            return new
