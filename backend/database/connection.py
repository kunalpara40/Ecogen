"""SQLite connection management."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .schema import REQUESTS_MIGRATION_COLUMNS, SCHEMA_SQL, USERS_MIGRATION_COLUMNS


class Database:
    """Thin wrapper around sqlite3 with consistent row factory and schema initialization."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._is_memory = self.db_path == ":memory:"
        self._persistent_conn: sqlite3.Connection | None = None
        if not self._is_memory:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        if self._is_memory:
            if self._persistent_conn is None:
                self._persistent_conn = sqlite3.connect(":memory:", check_same_thread=False)
                self._persistent_conn.row_factory = sqlite3.Row
            return self._persistent_conn
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def init_schema(self) -> None:
        conn = self.connect()
        try:
            conn.executescript(SCHEMA_SQL)
            # Run safe additive migrations on pre-existing databases
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(requests)").fetchall()
            }
            for col_name, col_type in REQUESTS_MIGRATION_COLUMNS:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE requests ADD COLUMN {col_name} {col_type}")
            existing_user_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            for col_name, col_type in USERS_MIGRATION_COLUMNS:
                if col_name not in existing_user_cols:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_requests_region ON requests(execution_region);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_requests_org ON requests(organisation);")
            conn.commit()
        finally:
            if not self._is_memory:
                conn.close()

    def close(self) -> None:
        if self._persistent_conn is not None:
            self._persistent_conn.close()
            self._persistent_conn = None
