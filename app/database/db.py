"""MODULE 12 (Data Layer) - Lưu lịch sử chẩn đoán và snapshot bằng SQLite."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from app.core.models import CheckResult, overall_status, summarize

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans(
    id INTEGER PRIMARY KEY AUTOINCREMENT, scan_type TEXT, started_at TEXT, finished_at TEXT,
    computer TEXT, overall TEXT, pass_count INT, warning_count INT, failed_count INT, unknown_count INT, meta TEXT);
CREATE TABLE IF NOT EXISTS results(
    id INTEGER PRIMARY KEY AUTOINCREMENT, scan_id INT REFERENCES scans(id) ON DELETE CASCADE,
    module TEXT, name TEXT, status TEXT, message TEXT, evidence TEXT, recommendation TEXT, timestamp TEXT);
CREATE INDEX IF NOT EXISTS idx_results_scan ON results(scan_id);
CREATE TABLE IF NOT EXISTS snapshots(
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, created_at TEXT, computer TEXT, note TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS idx_snapshots_kind ON snapshots(kind);
"""


class Database:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        return c

    # ------------------------------------------------------------ Scans
    def save_scan(self, scan_type: str, started: datetime, finished: datetime, results: list[CheckResult],
                  computer: str = "", meta: dict | None = None) -> int:
        counts = summarize(results)
        with self._lock, self._conn() as c:
            cur = c.execute(
                "INSERT INTO scans(scan_type, started_at, finished_at, computer, overall, pass_count, warning_count, "
                "failed_count, unknown_count, meta) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (scan_type, started.isoformat(timespec="seconds"), finished.isoformat(timespec="seconds"), computer,
                 overall_status(results).value, counts["Pass"], counts["Warning"], counts["Failed"], counts["Unknown"],
                 json.dumps(meta or {}, ensure_ascii=False, default=str)))
            scan_id = cur.lastrowid
            c.executemany(
                "INSERT INTO results(scan_id, module, name, status, message, evidence, recommendation, timestamp) "
                "VALUES (?,?,?,?,?,?,?,?)",
                [(scan_id, r.module, r.name, r.status.value, r.message, r.evidence, r.recommendation, r.timestamp)
                 for r in results])
        return scan_id

    def list_scans(self, search: str = "", limit: int = 500) -> list[dict]:
        sql = "SELECT * FROM scans s"
        params: list = []
        if search:
            like = f"%{search}%"
            sql += (" WHERE s.scan_type LIKE ? OR s.started_at LIKE ? OR s.computer LIKE ? OR s.overall LIKE ? "
                    "OR EXISTS (SELECT 1 FROM results r WHERE r.scan_id = s.id AND (r.name LIKE ? OR r.message LIKE ?))")
            params = [like] * 6
        sql += " ORDER BY s.id DESC LIMIT ?"
        params.append(limit)
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, params)]

    def get_scan(self, scan_id: int) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM scans WHERE id=?", (scan_id,)).fetchone()
            if not row:
                return None
            scan = dict(row)
            scan["meta"] = json.loads(scan.get("meta") or "{}")
            scan["results"] = [CheckResult.from_dict(dict(r)) for r in
                               c.execute("SELECT * FROM results WHERE scan_id=? ORDER BY id", (scan_id,))]
        return scan

    def latest_scan(self) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT id FROM scans ORDER BY id DESC LIMIT 1").fetchone()
        return self.get_scan(row["id"]) if row else None

    def delete_scan(self, scan_id: int) -> None:
        with self._lock, self._conn() as c:
            c.execute("DELETE FROM scans WHERE id=?", (scan_id,))

    # ------------------------------------------------------------ Snapshots
    def save_snapshot(self, kind: str, data, computer: str = "", note: str = "") -> int:
        with self._lock, self._conn() as c:
            cur = c.execute("INSERT INTO snapshots(kind, created_at, computer, note, data) VALUES (?,?,?,?,?)",
                            (kind, datetime.now().isoformat(timespec="seconds"), computer, note,
                             json.dumps(data, ensure_ascii=False, default=str)))
            return cur.lastrowid

    def list_snapshots(self, kind: str) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT id, kind, created_at, computer, note, length(data) AS size FROM snapshots WHERE kind=? ORDER BY id DESC",
                (kind,))]

    def get_snapshot(self, snap_id: int):
        with self._conn() as c:
            row = c.execute("SELECT data FROM snapshots WHERE id=?", (snap_id,)).fetchone()
        return json.loads(row["data"]) if row else None

    def delete_snapshot(self, snap_id: int) -> None:
        with self._lock, self._conn() as c:
            c.execute("DELETE FROM snapshots WHERE id=?", (snap_id,))
