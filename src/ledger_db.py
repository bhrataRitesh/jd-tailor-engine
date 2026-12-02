"""
Zero-Token SQLite Application Ledger & Question Answer Cache.
Provides deterministic SHA-256 deduplication across platforms and persists
verified screening question answers so unseen questions are never asked twice.
"""

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = REPO_ROOT / "data" / "applications.db"

BLOCKING_STATUSES = ("SUBMITTED", "NEEDS_CAPTCHA", "NEEDS_REVIEW", "SKIPPED_LOW_FIT")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_text(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def compute_dedup_hash(company: str, title: str) -> str:
    key = f"{normalize_text(company)}::{normalize_text(title)}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def compute_question_hash(question: str) -> str:
    norm = normalize_text(question)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


class LedgerDB:
    """SQLite state engine for applications, cached Q&As, and manual review queues."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS applications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dedup_hash TEXT NOT NULL UNIQUE,
                    platform TEXT NOT NULL,
                    company TEXT NOT NULL,
                    title TEXT NOT NULL,
                    job_url TEXT,
                    track TEXT NOT NULL,
                    match_score REAL DEFAULT 0.0,
                    pdf_path TEXT,
                    status TEXT NOT NULL,
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_apps_url ON applications(job_url);
                CREATE INDEX IF NOT EXISTS idx_apps_status ON applications(status);

                CREATE TABLE IF NOT EXISTS qa_cache (
                    question_hash TEXT PRIMARY KEY,
                    question_norm TEXT NOT NULL,
                    question_raw TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    field_type TEXT DEFAULT 'text',
                    source TEXT DEFAULT 'rule',
                    hits INTEGER DEFAULT 1,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS unknown_questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question_hash TEXT NOT NULL UNIQUE,
                    platform TEXT NOT NULL,
                    company TEXT,
                    title TEXT,
                    job_url TEXT,
                    question_raw TEXT NOT NULL,
                    field_type TEXT NOT NULL,
                    options_json TEXT DEFAULT '[]',
                    resolved_answer TEXT,
                    created_at TEXT NOT NULL
                );
            """)

    def is_duplicate(
        self,
        job_url: str,
        company: str,
        title: str,
        cooldown_days: int = 30,
    ) -> Tuple[bool, Optional[str]]:
        """Check URL match or company+title hash match within cooldown window."""
        d_hash = compute_dedup_hash(company, title)
        cutoff = (datetime.now(timezone.utc) - timedelta(days=cooldown_days)).isoformat()

        with self._conn() as conn:
            if job_url:
                row = conn.execute(
                    "SELECT status, created_at FROM applications WHERE job_url = ? LIMIT 1",
                    (job_url.strip(),),
                ).fetchone()
                if row and row["status"] in BLOCKING_STATUSES:
                    return True, f"URL already recorded ({row['status']})"

            row = conn.execute(
                """
                SELECT status, updated_at FROM applications
                WHERE dedup_hash = ? AND updated_at >= ? LIMIT 1
                """,
                (d_hash, cutoff),
            ).fetchone()
            if row and row["status"] in BLOCKING_STATUSES:
                return True, f"Company+Role matched within {cooldown_days}d ({row['status']})"

        return False, None

    def record_application(
        self,
        platform: str,
        company: str,
        title: str,
        job_url: str,
        track: str,
        match_score: float,
        pdf_path: str,
        status: str,
        notes: str = "",
    ) -> str:
        d_hash = compute_dedup_hash(company, title)
        now = _utc_now()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO applications (
                    dedup_hash, platform, company, title, job_url, track,
                    match_score, pdf_path, status, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dedup_hash) DO UPDATE SET
                    job_url = COALESCE(NULLIF(excluded.job_url, ''), applications.job_url),
                    track = excluded.track,
                    match_score = excluded.match_score,
                    pdf_path = excluded.pdf_path,
                    status = excluded.status,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (
                    d_hash,
                    platform,
                    company.strip(),
                    title.strip(),
                    job_url.strip(),
                    track,
                    match_score,
                    pdf_path,
                    status,
                    notes,
                    now,
                    now,
                ),
            )
        return d_hash

    def get_cached_answer(self, question_raw: str) -> Optional[str]:
        q_hash = compute_question_hash(question_raw)
        with self._conn() as conn:
            row = conn.execute(
                "SELECT answer FROM qa_cache WHERE question_hash = ?", (q_hash,)
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE qa_cache SET hits = hits + 1 WHERE question_hash = ?", (q_hash,)
            )
            return row["answer"]

    def cache_answer(
        self,
        question_raw: str,
        answer: str,
        field_type: str = "text",
        source: str = "human",
    ) -> None:
        q_hash = compute_question_hash(question_raw)
        q_norm = normalize_text(question_raw)
        now = _utc_now()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO qa_cache (
                    question_hash, question_norm, question_raw, answer, field_type, source, hits, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(question_hash) DO UPDATE SET
                    answer = excluded.answer,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                (q_hash, q_norm, question_raw.strip(), str(answer), field_type, source, now),
            )
            conn.execute(
                "UPDATE unknown_questions SET resolved_answer = ? WHERE question_hash = ?",
                (str(answer), q_hash),
            )

    def log_unknown_question(
        self,
        platform: str,
        company: str,
        title: str,
        job_url: str,
        question_raw: str,
        field_type: str,
        options: Optional[List[str]] = None,
    ) -> None:
        q_hash = compute_question_hash(question_raw)
        now = _utc_now()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO unknown_questions (
                    question_hash, platform, company, title, job_url,
                    question_raw, field_type, options_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(question_hash) DO NOTHING
                """,
                (
                    q_hash,
                    platform,
                    company,
                    title,
                    job_url,
                    question_raw.strip(),
                    field_type,
                    json.dumps(options or []),
                    now,
                ),
            )

    def get_pending_unknowns(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM unknown_questions WHERE resolved_answer IS NULL ORDER BY created_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_recent_applications(self, limit: int = 25) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM applications ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_summary_stats(self) -> Dict[str, Any]:
        with self._conn() as conn:
            by_status = {
                r["status"]: r["cnt"]
                for r in conn.execute("SELECT status, COUNT(*) as cnt FROM applications GROUP BY status").fetchall()
            }
            by_track = {
                r["track"]: r["cnt"]
                for r in conn.execute("SELECT track, COUNT(*) as cnt FROM applications GROUP BY track").fetchall()
            }
            pending_unknowns = conn.execute(
                "SELECT COUNT(*) as cnt FROM unknown_questions WHERE resolved_answer IS NULL"
            ).fetchone()["cnt"]
            cache_size = conn.execute("SELECT COUNT(*) as cnt FROM qa_cache").fetchone()["cnt"]
            return {
                "by_status": by_status,
                "by_track": by_track,
                "pending_unknown_questions": pending_unknowns,
                "cached_qa_rules": cache_size,
            }
