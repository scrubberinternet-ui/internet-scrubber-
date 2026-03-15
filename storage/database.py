"""SQLite database connection and CRUD operations."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from storage.models import SCHEMA_SQL


class Database:
    def __init__(self, db_path: str = "data/scrubber.db"):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self):
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---- raw_content ----

    def insert_raw_content(self, source: str, content_id: str, title: str,
                           body: str, author: str, url: str,
                           platform_metadata: Optional[dict] = None) -> Optional[int]:
        """Insert a raw content row. Returns row id, or None if duplicate."""
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    """INSERT INTO raw_content (source, content_id, title, body, author, url, platform_metadata)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (source, content_id, title, body, author, url,
                     json.dumps(platform_metadata) if platform_metadata else None)
                )
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                return None  # duplicate content_id

    def get_unprocessed_content(self, limit: int = 100) -> list[dict]:
        """Get raw content that hasn't been through keyword filtering yet."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT r.* FROM raw_content r
                   LEFT JOIN keyword_matches k ON r.id = k.raw_content_id
                   WHERE k.id IS NULL
                   ORDER BY r.fetched_at DESC LIMIT ?""",
                (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- keyword_matches ----

    def insert_keyword_match(self, raw_content_id: int, pattern_scores: dict,
                             total_score: float) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO keyword_matches (raw_content_id, pattern_scores, total_score)
                   VALUES (?, ?, ?)""",
                (raw_content_id, json.dumps(pattern_scores), total_score)
            )
            return cursor.lastrowid

    def get_unanalyzed_matches(self, min_score: float = 3.0, limit: int = 50) -> list[dict]:
        """Get keyword matches above threshold that haven't been sent to Claude yet."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT k.*, r.title, r.body, r.url, r.source, r.author
                   FROM keyword_matches k
                   JOIN raw_content r ON k.raw_content_id = r.id
                   LEFT JOIN opportunities o ON k.raw_content_id = o.raw_content_id
                   WHERE k.total_score >= ? AND o.id IS NULL
                   ORDER BY k.total_score DESC LIMIT ?""",
                (min_score, limit)
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- opportunities ----

    def insert_opportunity(self, raw_content_id: int, opportunity_score: float,
                           market_size_estimate: str, ai_feasibility: float,
                           willingness_to_pay: float, competition_level: str,
                           suggested_approach: str, claude_analysis: dict) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO opportunities
                   (raw_content_id, opportunity_score, market_size_estimate,
                    ai_feasibility, willingness_to_pay, competition_level,
                    suggested_approach, claude_analysis)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (raw_content_id, opportunity_score, market_size_estimate,
                 ai_feasibility, willingness_to_pay, competition_level,
                 suggested_approach, json.dumps(claude_analysis))
            )
            return cursor.lastrowid

    def get_opportunities(self, status: Optional[str] = None,
                          min_score: Optional[float] = None,
                          limit: int = 50) -> list[dict]:
        with self._connect() as conn:
            query = """SELECT o.*, r.title, r.body, r.url, r.source, r.author
                       FROM opportunities o
                       JOIN raw_content r ON o.raw_content_id = r.id
                       WHERE 1=1"""
            params = []
            if status:
                query += " AND o.status = ?"
                params.append(status)
            if min_score is not None:
                query += " AND o.opportunity_score >= ?"
                params.append(min_score)
            query += " ORDER BY o.opportunity_score DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def update_opportunity_status(self, opportunity_id: int, status: str,
                                  user_notes: Optional[str] = None):
        with self._connect() as conn:
            if user_notes is not None:
                conn.execute(
                    "UPDATE opportunities SET status = ?, user_notes = ? WHERE id = ?",
                    (status, user_notes, opportunity_id)
                )
            else:
                conn.execute(
                    "UPDATE opportunities SET status = ? WHERE id = ?",
                    (status, opportunity_id)
                )

    # ---- job_runs ----

    def start_job_run(self, job_name: str) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO job_runs (job_name) VALUES (?)", (job_name,)
            )
            return cursor.lastrowid

    def finish_job_run(self, job_id: int, items_fetched: int = 0,
                       items_passed_tier1: int = 0, items_passed_tier2: int = 0,
                       errors: Optional[str] = None, status: str = "completed"):
        with self._connect() as conn:
            conn.execute(
                """UPDATE job_runs
                   SET finished_at = CURRENT_TIMESTAMP, items_fetched = ?,
                       items_passed_tier1 = ?, items_passed_tier2 = ?,
                       errors = ?, status = ?
                   WHERE id = ?""",
                (items_fetched, items_passed_tier1, items_passed_tier2,
                 errors, status, job_id)
            )

    def get_recent_jobs(self, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM job_runs ORDER BY started_at DESC LIMIT ?",
                (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- stats ----

    def get_funnel_stats(self) -> dict:
        with self._connect() as conn:
            raw = conn.execute("SELECT COUNT(*) FROM raw_content").fetchone()[0]
            matched = conn.execute("SELECT COUNT(*) FROM keyword_matches").fetchone()[0]
            opportunities = conn.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0]
            return {"raw_content": raw, "keyword_matches": matched, "opportunities": opportunities}
