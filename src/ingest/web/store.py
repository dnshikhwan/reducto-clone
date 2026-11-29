"""SQLite job records and on-disk folders for dashboard uploads and results."""
import contextlib
import json
import re
import shutil
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

_HEX_ID = re.compile(r"^[0-9a-f]{32}$")
APPROVAL_STATUSES = ("pending", "approved", "rejected")


@dataclass(frozen=True)
class Job:
    id: str
    name: str
    suffix: str
    state: str
    stage: str | None
    questions: int
    queued_at: float
    started_at: float | None
    finished_at: float | None
    error: str | None
    status: str | None
    to_check: int | None
    model_error: str | None
    approval_status: str = "pending"


class JobStore:
    """Thread-safe SQLite store and folder manager for invoice jobs."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._db_path = self.root / "jobs.db"
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self._db_path, timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return contextlib.closing(conn)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    queue_seq INTEGER NOT NULL,
                    id TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    suffix TEXT NOT NULL,
                    state TEXT NOT NULL,
                    stage TEXT,
                    questions INTEGER NOT NULL DEFAULT 0,
                    queued_at REAL NOT NULL,
                    started_at REAL,
                    finished_at REAL,
                    error TEXT,
                    status TEXT,
                    to_check INTEGER,
                    model_error TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            # Added after the first release: databases made before it are upgraded in place.
            conn.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
            if "approval_status" not in columns:
                conn.execute(
                    "ALTER TABLE jobs ADD COLUMN approval_status TEXT NOT NULL DEFAULT 'pending'"
                )
            conn.execute("COMMIT")

    def _row_to_job(self, row: sqlite3.Row) -> Job:
        return Job(
            id=row["id"],
            name=row["name"],
            suffix=row["suffix"],
            state=row["state"],
            stage=row["stage"],
            questions=row["questions"],
            queued_at=row["queued_at"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            error=row["error"],
            status=row["status"],
            to_check=row["to_check"],
            model_error=row["model_error"],
            approval_status=row["approval_status"],
        )

    def folder(self, job_id: str) -> Path:
        if not _HEX_ID.fullmatch(job_id):
            raise ValueError(f"Invalid job id: {job_id!r}")
        return self.root / job_id

    def add(self, name: str, suffix: str, data: bytes) -> Job:
        job_id = uuid.uuid4().hex
        job_dir = self.folder(job_id)
        job_dir.mkdir(parents=True, exist_ok=False)
        (job_dir / f"source{suffix}").write_bytes(data)
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            max_q = conn.execute("SELECT COALESCE(MAX(queue_seq), 0) FROM jobs").fetchone()[0]
            conn.execute(
                """
                INSERT INTO jobs (
                    queue_seq, id, name, suffix, state, stage, questions, queued_at
                ) VALUES (?, ?, ?, ?, 'queued', NULL, 0, ?)
                """,
                (max_q + 1, job_id, name, suffix, now),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            conn.execute("COMMIT")
        return self._row_to_job(row)

    def get(self, job_id: str) -> Job | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE id = ? AND state != 'deleting'", (job_id,)
            ).fetchone()
        return None if row is None else self._row_to_job(row)

    def list(self) -> list[Job]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE state != 'deleting' ORDER BY seq DESC"
            ).fetchall()
        return [self._row_to_job(row) for row in rows]

    def queue_positions(self) -> dict[str, int]:
        """Return 1-based queue position for each queued job, ordered oldest-queued first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id FROM jobs WHERE state = 'queued' ORDER BY queue_seq ASC"
            ).fetchall()
        return {row["id"]: idx for idx, row in enumerate(rows, start=1)}

    def claim_next(self) -> Job | None:
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id FROM jobs WHERE state = 'queued' ORDER BY queue_seq ASC LIMIT 1"
            ).fetchone()
            if row is None:
                conn.execute("COMMIT")
                return None
            job_id = row["id"]
            cur = conn.execute(
                """
                UPDATE jobs
                SET state = 'running', stage = 'reading', questions = 0,
                    started_at = ?, finished_at = NULL, error = NULL
                WHERE id = ? AND state = 'queued'
                """,
                (now, job_id),
            )
            if cur.rowcount == 0:
                conn.execute("COMMIT")
                return None
            claimed = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            conn.execute("COMMIT")
        return self._row_to_job(claimed)

    def set_stage(self, job_id: str, stage: str | None) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET stage = ? WHERE id = ? AND state = 'running'",
                (stage, job_id),
            )

    def set_questions(self, job_id: str, n: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET questions = ? WHERE id = ? AND state = 'running'",
                (n, job_id),
            )

    def finish(self, job_id: str, view: dict) -> None:
        job_dir = self.folder(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        (job_dir / "result.json").write_text(
            json.dumps(view, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET state = 'done', stage = NULL, finished_at = ?, error = NULL,
                    status = ?, to_check = ?, model_error = ?
                WHERE id = ?
                """,
                (
                    now,
                    view.get("status"),
                    view.get("to_check"),
                    view.get("model_error"),
                    job_id,
                ),
            )

    def fail(self, job_id: str, error: str) -> None:
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET state = 'failed', stage = NULL, finished_at = ?, error = ?
                WHERE id = ?
                """,
                (now, error, job_id),
            )

    def set_approval(self, job_id: str, approval_status: str) -> Job | None:
        """Record a decision on a finished job; None if no finished job has this id."""
        if approval_status not in APPROVAL_STATUSES:
            raise ValueError(f"Invalid approval status: {approval_status!r}")
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE jobs SET approval_status = ? WHERE id = ? AND state = 'done'",
                (approval_status, job_id),
            )
        return self.get(job_id) if cur.rowcount else None

    def retry(self, job_id: str) -> bool:
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            max_q = conn.execute("SELECT COALESCE(MAX(queue_seq), 0) FROM jobs").fetchone()[0]
            cur = conn.execute(
                """
                UPDATE jobs
                SET state = 'queued', queue_seq = ?, stage = NULL, questions = 0,
                    queued_at = ?, started_at = NULL, finished_at = NULL,
                    error = NULL, status = NULL, to_check = NULL, model_error = NULL,
                    approval_status = 'pending'
                WHERE id = ?
                  AND (state = 'failed' OR (state = 'done' AND model_error IS NOT NULL))
                """,
                (max_q + 1, now, job_id),
            )
            conn.execute("COMMIT")
            if cur.rowcount == 0:
                return False

        job_dir = self.folder(job_id)
        (job_dir / "result.json").unlink(missing_ok=True)
        pages_dir = job_dir / "pages"
        if pages_dir.exists():
            shutil.rmtree(pages_dir)
        return True

    def delete(self, job_id: str) -> bool:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT state FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if row is None or row["state"] in ("running", "deleting"):
                conn.execute("COMMIT")
                return False
            previous_state = row["state"]
            cur = conn.execute(
                "UPDATE jobs SET state = 'deleting' WHERE id = ? AND state = ?",
                (job_id, previous_state),
            )
            conn.execute("COMMIT")
            if cur.rowcount == 0:
                return False

        job_dir = self.folder(job_id)
        try:
            if job_dir.exists():
                shutil.rmtree(job_dir)
        except OSError:
            with self._connect() as conn:
                conn.execute(
                    "UPDATE jobs SET state = ? WHERE id = ? AND state = 'deleting'",
                    (previous_state, job_id),
                )
            raise

        with self._connect() as conn:
            conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        return True

    def recover(self) -> int:
        now = time.time()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE jobs
                SET state = 'failed', stage = NULL, finished_at = ?, error = 'interrupted'
                WHERE state = 'running'
                """,
                (now,),
            )
            return cur.rowcount

    def has_queued(self) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM jobs WHERE state = 'queued' LIMIT 1"
            ).fetchone()
        return row is not None

    @property
    def paused(self) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = 'paused'"
            ).fetchone()
        return row is not None and row["value"] == "1"

    @paused.setter
    def paused(self, value: bool) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES ('paused', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                ("1" if value else "0",),
            )

    def view(self, job_id: str) -> dict | None:
        try:
            result_path = self.folder(job_id) / "result.json"
        except ValueError:
            return None
        if not result_path.is_file():
            return None
        return json.loads(result_path.read_text(encoding="utf-8"))
