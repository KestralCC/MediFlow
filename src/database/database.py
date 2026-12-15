"""SQLite storage for the conversion history and the application settings."""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from src.utils.paths import user_data_dir

log = logging.getLogger("mediflow.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    original_name  TEXT NOT NULL,
    converted_name TEXT NOT NULL DEFAULT '',
    source_format  TEXT NOT NULL DEFAULT '',
    output_format  TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    status         TEXT NOT NULL,
    output_path    TEXT NOT NULL DEFAULT '',
    source_path    TEXT NOT NULL DEFAULT '',
    kind           TEXT NOT NULL DEFAULT '',
    options        TEXT NOT NULL DEFAULT '{}',
    message        TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_history_id ON history(id DESC);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


@dataclass
class HistoryEntry:
    id: int
    original_name: str
    converted_name: str
    source_format: str
    output_format: str
    created_at: str
    status: str
    output_path: str
    source_path: str
    kind: str
    options: dict
    message: str


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class Database:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else user_data_dir() / "mediflow.db"
        self._lock = threading.Lock()
        try:
            self._create()
        except sqlite3.DatabaseError:
            # Unreadable file: keep it aside for inspection and start with a fresh database.
            backup = self.path.with_name(self.path.name + ".corrupt")
            log.error("Database %s is corrupt; moving it to %s", self.path, backup)
            self.path.replace(backup)
            self._create()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _create(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)

    # ---------------------------------------------------------------- history
    def add_history(self, *, original_name: str, converted_name: str = "", source_format: str = "",
                    output_format: str = "", status: str, output_path: str = "",
                    source_path: str = "", kind: str = "", options: dict | None = None,
                    message: str = "") -> int:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, closing(self._connect()) as conn, conn:
            cur = conn.execute(
                "INSERT INTO history (original_name, converted_name, source_format, output_format,"
                " created_at, status, output_path, source_path, kind, options, message)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (original_name, converted_name, source_format, output_format, now, status,
                 output_path, source_path, kind, json.dumps(options or {}), message))
            return int(cur.lastrowid)

    @staticmethod
    def _entry(row: sqlite3.Row) -> HistoryEntry:
        try:
            options = json.loads(row["options"])
        except json.JSONDecodeError:
            options = {}
        return HistoryEntry(row["id"], row["original_name"], row["converted_name"],
                            row["source_format"], row["output_format"], row["created_at"],
                            row["status"], row["output_path"], row["source_path"], row["kind"],
                            options if isinstance(options, dict) else {}, row["message"])

    def search_history(self, text: str = "", limit: int = 500) -> list[HistoryEntry]:
        sql, args = "SELECT * FROM history", []
        text = text.strip()
        if text:
            like = f"%{_escape_like(text)}%"
            cols = ("original_name", "converted_name", "source_format", "output_format", "status")
            sql += " WHERE " + " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in cols)
            args = [like] * len(cols)
        sql += " ORDER BY id DESC LIMIT ?"
        with self._lock, closing(self._connect()) as conn:
            return [self._entry(r) for r in conn.execute(sql, (*args, limit))]

    def get_history(self, entry_id: int) -> HistoryEntry | None:
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
        return self._entry(row) if row else None

    def count_history(self) -> int:
        with self._lock, closing(self._connect()) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM history").fetchone()[0])

    def delete_history(self, entry_id: int) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM history WHERE id = ?", (entry_id,))

    def clear_history(self) -> int:
        with self._lock, closing(self._connect()) as conn, conn:
            return conn.execute("DELETE FROM history").rowcount

    def prune_history(self, limit: int) -> None:
        """Keep only the newest `limit` entries (limit <= 0 means unlimited)."""
        if limit <= 0:
            return
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM history WHERE id NOT IN "
                         "(SELECT id FROM history ORDER BY id DESC LIMIT ?)", (limit,))

    # --------------------------------------------------------------- settings
    def all_settings(self) -> dict:
        out = {}
        with self._lock, closing(self._connect()) as conn:
            for row in conn.execute("SELECT key, value FROM settings"):
                try:
                    out[row["key"]] = json.loads(row["value"])
                except json.JSONDecodeError:
                    continue
        return out

    def set_setting(self, key: str, value) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (key, json.dumps(value)))
