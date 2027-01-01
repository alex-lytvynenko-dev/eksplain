"""Findings history and mute rules, kept in SQLite so they survive a restart.

One row per finding id holds when that finding's problem was first seen and when the
finding was resolved. "New", "resolved" and "first seen" are about problems (findings
that share `problem_key`), so a replaced pod is neither a fixed fault nor a new one. A
problem that comes back within `REOPEN_WITHIN` carries on; after that it counts as new.
Each recorded scan also leaves one summary row, for the score trend and "what changed
since the last scan".

If the database file cannot be used, history is kept in memory and `persistent` is
False, so a read-only filesystem never stops the scans.
"""

from __future__ import annotations

import sqlite3
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import structlog
from pydantic import BaseModel

from eksplain.models import SEVERITY_ORDER, Finding, Mute, MuteScope, health_score

logger = structlog.get_logger(__name__)

MEMORY = ":memory:"
# The gap a replaced pod can leave before its successor shows the same fault.
REOPEN_WITHIN = timedelta(minutes=10)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS findings (
    id TEXT PRIMARY KEY, check_id TEXT NOT NULL, first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL, resolved_at TEXT, data TEXT NOT NULL, problem TEXT);
CREATE TABLE IF NOT EXISTS scans (
    at TEXT PRIMARY KEY, health_score INTEGER NOT NULL, critical INTEGER NOT NULL,
    high INTEGER NOT NULL, medium INTEGER NOT NULL, low INTEGER NOT NULL,
    info INTEGER NOT NULL, new INTEGER NOT NULL, resolved INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS alerts (id TEXT PRIMARY KEY, sent_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mutes (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class HistoryPoint(BaseModel):
    at: datetime
    health_score: int
    critical: int
    high: int
    medium: int
    low: int
    info: int
    new: int
    resolved: int
    aws_skipped: bool
    """AWS did not answer, so the EKS checks are missing from this score."""
    failed_checks: int
    """Checks that crashed, and so are missing from this score."""


@dataclass
class Record:
    finding: Finding
    first_seen: datetime
    resolved_at: datetime | None


def _stamp(when: datetime) -> str:
    """Fixed-width UTC text, so that string order is time order."""
    return when.astimezone(UTC).isoformat(timespec="microseconds")


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _migrate(db: sqlite3.Connection) -> None:
    columns = {row[1] for row in db.execute("PRAGMA table_info(scans)")}
    for column in ("aws_skipped", "failed_checks"):
        if column not in columns:
            db.execute(f"ALTER TABLE scans ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0")
    if "problem" not in {row[1] for row in db.execute("PRAGMA table_info(findings)")}:
        db.execute("ALTER TABLE findings ADD COLUMN problem TEXT")
    # Writing also proves that the file can be written to.
    db.execute("PRAGMA user_version = 3")
    db.commit()


def _connect(path: str) -> sqlite3.Connection:
    if path != MEMORY:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, check_same_thread=False, timeout=5)
    try:
        if path != MEMORY:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA synchronous = NORMAL")  # spare the Pi's SD card
        db.executescript(_SCHEMA)
        _migrate(db)
    except sqlite3.Error:
        db.close()
        raise
    return db


class History:
    def __init__(self, path: str, retention_days: int = 30) -> None:
        self.retention = timedelta(days=retention_days)
        self.persistent = path != MEMORY
        self._lock = threading.RLock()
        try:
            resolved = path if path == MEMORY else str(Path(path).expanduser())
            self._db = _connect(resolved)
        except (OSError, RuntimeError, sqlite3.Error):
            logger.error("history_unavailable_using_memory", path=path, exc_info=True)
            self.persistent = False
            self._db = _connect(MEMORY)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -- scans -----------------------------------------------------------------

    def record_scan(
        self,
        at: datetime,
        findings: list[Finding],
        keep_open: Callable[[str], bool],
        aws_skipped: bool = False,
        failed_checks: int = 0,
    ) -> None:
        """Record a scan that read the cluster. `keep_open(check_id)` says that this
        scan could not evaluate the check, so its missing findings are not resolved."""
        now = _stamp(at)
        cutoff = _stamp(at - self.retention)
        current = {f.id: f for f in findings}
        with self._lock, self._db:
            baseline = (
                self._db.execute(
                    "INSERT OR IGNORE INTO meta VALUES ('baseline_at', ?)", (now,)
                ).rowcount
                == 1
            )
            # Rows that are open, or were until recently: their problems carry on.
            open_rows: dict[str, tuple[str, str]] = {}
            since: dict[str, str] = {}
            for finding_id, check_id, problem, first_seen, resolved_at in self._db.execute(
                "SELECT id, check_id, COALESCE(problem, id), first_seen, resolved_at "
                "FROM findings WHERE resolved_at IS NULL OR resolved_at >= ?",
                (_stamp(at - REOPEN_WITHIN),),
            ):
                since[problem] = min(first_seen, since.get(problem, first_seen))
                if resolved_at is None:
                    open_rows[finding_id] = (check_id, problem)
            for finding in current.values():
                data = finding.model_dump_json()
                if finding.id in open_rows:
                    self._db.execute(
                        "UPDATE findings SET last_seen = ?, data = ?, problem = ? WHERE id = ?",
                        (now, data, finding.problem_key, finding.id),
                    )
                else:
                    self._db.execute(
                        "INSERT OR REPLACE INTO findings (id, check_id, first_seen, last_seen, "
                        "resolved_at, data, problem) VALUES (?, ?, ?, ?, NULL, ?, ?)",
                        (
                            finding.id,
                            finding.check_id,
                            since.get(finding.problem_key, now),
                            now,
                            data,
                            finding.problem_key,
                        ),
                    )
            gone = {
                finding_id: problem
                for finding_id, (check_id, problem) in open_rows.items()
                if finding_id not in current and not keep_open(check_id)
            }
            self._db.executemany(
                "UPDATE findings SET resolved_at = ? WHERE id = ?",
                [(now, finding_id) for finding_id in gone],
            )
            problems = {f.problem_key for f in current.values()}
            kept = {p for i, (_, p) in open_rows.items() if i not in gone}
            new = 0 if baseline else len(problems - since.keys())
            resolved = len(set(gone.values()) - problems - kept)

            active = self._active(list(current.values()), at)
            worst: dict[str, int] = {}
            for f in active:
                rank = SEVERITY_ORDER.index(f.severity)
                worst[f.problem_key] = min(rank, worst.get(f.problem_key, rank))
            counts = [
                sum(rank == index for rank in worst.values())
                for index in range(len(SEVERITY_ORDER))
            ]
            self._db.execute(
                "INSERT OR REPLACE INTO scans (at, health_score, critical, high, medium, low, "
                "info, new, resolved, aws_skipped, failed_checks) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (now, health_score(active), *counts, new, resolved, aws_skipped, failed_checks),
            )
            self._db.execute("DELETE FROM scans WHERE at < ?", (cutoff,))
            self._db.execute(
                "DELETE FROM findings WHERE COALESCE(resolved_at, last_seen) < ?", (cutoff,)
            )
            self._db.execute("DELETE FROM alerts WHERE sent_at < ?", (cutoff,))

    def records(self, finding_ids: list[str] | None = None) -> dict[str, Record]:
        """Stored findings by id: all of them, or only the ones asked for."""
        sql = "SELECT id, data, first_seen, resolved_at FROM findings"
        with self._lock:
            if finding_ids is None:
                rows = self._db.execute(sql).fetchall()
            else:
                rows = [
                    row
                    for finding_id in finding_ids
                    for row in self._db.execute(sql + " WHERE id = ?", (finding_id,))
                ]
        return {row[0]: self._record(row[1], row[2], row[3]) for row in rows}

    def previous_scan_at(self) -> datetime | None:
        """When the scan before the latest one was recorded."""
        with self._lock:
            row = self._db.execute(
                "SELECT at FROM scans ORDER BY at DESC LIMIT 1 OFFSET 1"
            ).fetchone()
        return _parse(row[0]) if row else None

    def changes(self, since: datetime) -> tuple[list[Record], list[Record]]:
        """The findings of problems that appeared after `since` and are still there,
        and of problems that went away after it. What the very first scan found does
        not count as new."""
        after = _stamp(since)
        with self._lock:
            baseline = self._db.execute(
                "SELECT value FROM meta WHERE key = 'baseline_at'"
            ).fetchone()
            new = self._db.execute(
                "SELECT data, first_seen, resolved_at FROM findings "
                "WHERE resolved_at IS NULL AND first_seen > ? AND first_seen != ?",
                (after, baseline[0] if baseline else ""),
            ).fetchall()
            rows = self._db.execute(
                "SELECT data, first_seen, resolved_at, COALESCE(problem, id) FROM findings "
                "WHERE resolved_at > ? AND COALESCE(problem, id) NOT IN "
                "(SELECT COALESCE(problem, id) FROM findings WHERE resolved_at IS NULL) "
                "ORDER BY resolved_at DESC",
                (after,),
            ).fetchall()
        # Only what was still there when the problem ended: not pods replaced earlier.
        ended: dict[str, str] = {}
        for _, _, resolved_at, problem in rows:
            ended.setdefault(problem, resolved_at)
        resolved = [row[:3] for row in rows if row[2] == ended[row[3]]]
        return [self._record(*r) for r in new], [self._record(*r) for r in resolved]

    def points(self, since: datetime, limit: int = 200) -> list[HistoryPoint]:
        """Scan summaries after `since`, oldest first, thinned to at most `limit`.
        A thinned point shows the last scan of its group and the group's changes."""
        with self._lock:
            cursor = self._db.execute(
                "SELECT * FROM scans WHERE at > ? ORDER BY at", (_stamp(since),)
            )
            names = [column[0] for column in cursor.description]
            rows = [dict(zip(names, row, strict=True)) for row in cursor]
        size = max(1, -(-len(rows) // limit))
        points = []
        for start in range(0, len(rows), size):
            group = rows[start : start + size]
            points.append(
                HistoryPoint.model_validate(
                    group[-1]
                    | {
                        "new": sum(r["new"] for r in group),
                        "resolved": sum(r["resolved"] for r in group),
                        "aws_skipped": any(r["aws_skipped"] for r in group),
                        "failed_checks": max(r["failed_checks"] for r in group),
                    }
                )
            )
        return points

    # -- alerts ----------------------------------------------------------------

    def unsent(
        self, findings: list[Finding], since: datetime, until: datetime, resend_after: datetime
    ) -> list[Finding]:
        """The unmuted findings of the problems among `findings` that started between
        `since` and `until` and have not been sent. A problem sent after `resend_after`
        stays quiet even if it went away and came back. What the very first scan found
        is the starting point, not news."""
        records = self.records([f.id for f in findings])
        with self._lock:
            sent = dict(self._db.execute("SELECT id, sent_at FROM alerts"))
            baseline = self._db.execute(
                "SELECT value FROM meta WHERE key = 'baseline_at'"
            ).fetchone()
        unsent = []
        for finding in self._active(findings, until):
            record = records.get(finding.id)
            if record is None or record.resolved_at is not None:
                continue
            first = _stamp(record.first_seen)
            if not _stamp(since) <= first <= _stamp(until) or (baseline and first == baseline[0]):
                continue
            last = sent.get(finding.problem_key)
            if last is not None and (last >= first or last > _stamp(resend_after)):
                continue
            unsent.append(finding)
        return unsent

    def mark_sent(self, problems: list[str], at: datetime) -> None:
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO alerts VALUES (?, ?)",
                [(problem, _stamp(at)) for problem in problems],
            )

    # -- mutes -----------------------------------------------------------------

    def mutes(self, at: datetime | None = None) -> list[Mute]:
        """Mutes in force, oldest first."""
        at = at or datetime.now(UTC)
        with self._lock:
            rows = self._db.execute("SELECT data FROM mutes").fetchall()
        mutes = [Mute.model_validate_json(row[0]) for row in rows]
        return sorted(
            (m for m in mutes if m.expires_at is None or m.expires_at > at),
            key=lambda m: m.created_at,
        )

    def add_mute(
        self, finding: Finding, scope: MuteScope, reason: str | None, hours: float | None
    ) -> Mute:
        """Mute `finding`'s fault at the given scope, replacing a mute of the same thing."""
        now = datetime.now(UTC)
        mute = Mute(
            id=uuid.uuid4().hex,
            scope=scope,
            check_id=finding.check_id,
            namespace=None if scope == MuteScope.CHECK else finding.resource.namespace,
            finding_id=finding.id if scope == MuteScope.FINDING else None,
            title=finding.title,
            reason=reason,
            created_at=now,
            expires_at=now + timedelta(hours=hours) if hours is not None else None,
        )
        same = (mute.scope, mute.check_id, mute.namespace, mute.finding_id)
        with self._lock, self._db:
            for old in self.mutes(now):
                if (old.scope, old.check_id, old.namespace, old.finding_id) == same:
                    self._db.execute("DELETE FROM mutes WHERE id = ?", (old.id,))
            self._db.execute("INSERT INTO mutes VALUES (?, ?)", (mute.id, mute.model_dump_json()))
        return mute

    def remove_mute(self, mute_id: str) -> bool:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM mutes WHERE id = ?", (mute_id,)).rowcount > 0

    # -- helpers ---------------------------------------------------------------

    def _active(self, findings: list[Finding], at: datetime) -> list[Finding]:
        mutes = self.mutes(at)
        return [f for f in findings if not any(m.matches(f) for m in mutes)]

    @staticmethod
    def _record(data: str, first_seen: str, resolved_at: str | None) -> Record:
        return Record(
            finding=Finding.model_validate_json(data),
            first_seen=_parse(first_seen),
            resolved_at=_parse(resolved_at) if resolved_at else None,
        )
