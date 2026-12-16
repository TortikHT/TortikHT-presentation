from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from models import PresentationRequest


class Database:
    """Persistent access list, daily limits and presentation history."""

    def __init__(self, path: Path):
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS allowed_users (
                    telegram_id INTEGER PRIMARY KEY,
                    added_by INTEGER NOT NULL,
                    added_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS generations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    telegram_id INTEGER NOT NULL,
                    topic TEXT NOT NULL,
                    slides INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    gamma_id TEXT,
                    gamma_url TEXT,
                    credits_used INTEGER,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    finished_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_generation_limit
                ON generations(telegram_id, created_at, status);
            """)
            columns = {
                row["name"]
                for row in db.execute("PRAGMA table_info(generations)").fetchall()
            }
            if "credits_used" not in columns:
                db.execute("ALTER TABLE generations ADD COLUMN credits_used INTEGER")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def now() -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")

    def is_allowed(self, user_id: int) -> bool:
        with self.connect() as db:
            return db.execute(
                "SELECT 1 FROM allowed_users WHERE telegram_id=?", (user_id,)
            ).fetchone() is not None

    def allow(self, user_id: int, admin_id: int) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO allowed_users VALUES (?,?,?)",
                (user_id, admin_id, self.now()),
            )

    def deny(self, user_id: int) -> bool:
        with self.connect() as db:
            return db.execute(
                "DELETE FROM allowed_users WHERE telegram_id=?", (user_id,)
            ).rowcount > 0

    def reserve(self, user_id: int, request: PresentationRequest, limit: int) -> int | None:
        today = datetime.now().astimezone().date().isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            used = db.execute(
                """SELECT COUNT(*) FROM generations
                   WHERE telegram_id=? AND substr(created_at,1,10)=?
                   AND status IN ('processing','completed')""",
                (user_id, today),
            ).fetchone()[0]
            if used >= limit:
                return None
            cursor = db.execute(
                """INSERT INTO generations
                   (telegram_id,topic,slides,status,created_at)
                   VALUES (?,?,?,'processing',?)""",
                (user_id, request.topic, request.slides, self.now()),
            )
            return int(cursor.lastrowid)

    def set_gamma_id(self, row_id: int, gamma_id: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE generations SET gamma_id=? WHERE id=?", (gamma_id, row_id))

    def finish(
        self,
        row_id: int,
        gamma_url: str | None,
        credits_used: int | None = None,
    ) -> None:
        with self.connect() as db:
            db.execute(
                """UPDATE generations
                   SET status='completed',gamma_url=?,credits_used=?,finished_at=?
                   WHERE id=?""",
                (gamma_url, credits_used, self.now(), row_id),
            )

    def fail(self, row_id: int, error: str) -> None:
        with self.connect() as db:
            db.execute(
                "UPDATE generations SET status='failed',error=?,finished_at=? WHERE id=?",
                (error[:1000], self.now(), row_id),
            )

    def usage(self, user_id: int) -> int:
        today = datetime.now().astimezone().date().isoformat()
        with self.connect() as db:
            return int(db.execute(
                """SELECT COUNT(*) FROM generations
                   WHERE telegram_id=? AND substr(created_at,1,10)=?
                   AND status IN ('processing','completed')""",
                (user_id, today),
            ).fetchone()[0])

    def history(self, user_id: int | None, limit: int = 10) -> list[sqlite3.Row]:
        with self.connect() as db:
            if user_id is None:
                return db.execute(
                    "SELECT * FROM generations ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            return db.execute(
                "SELECT * FROM generations WHERE telegram_id=? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()

