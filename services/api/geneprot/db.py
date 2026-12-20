"""SQLite connection and migration helpers for durable GeneProt state."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def _apply_migration(connection: sqlite3.Connection, version: int, script: str) -> None:
    """Commit a schema change and its version marker as one SQLite transaction."""

    try:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute(
            "SELECT 1 FROM schema_migrations WHERE version = ?", (version,)
        ).fetchone():
            connection.commit()
            return

        # executescript commits any open transaction before running SQL.
        start = 0
        for end, character in enumerate(script, start=1):
            if character == ";" and sqlite3.complete_statement(script[start:end]):
                connection.execute(script[start:end])
                start = end
        if script[start:].strip():
            connection.execute(script[start:])
        connection.execute(
            "INSERT INTO schema_migrations(version, applied_at) "
            "VALUES (?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))",
            (version,),
        )
        connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.migrate()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            # SQLite can return BUSY immediately when two connections enable WAL.
            deadline = time.monotonic() + 5
            while True:
                try:
                    connection.execute("PRAGMA journal_mode = WAL").close()
                    break
                except sqlite3.OperationalError as error:
                    if (
                        error.sqlite_errorcode != sqlite3.SQLITE_BUSY
                        or time.monotonic() >= deadline
                    ):
                        raise
                    time.sleep(0.05)
        except Exception:
            connection.close()
            raise
        return connection

    @contextmanager
    def transaction(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def migrate(self) -> None:
        migrations = sorted((Path(__file__).with_name("migrations")).glob("*.sql"))
        connection = self.connect()
        try:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            applied = {
                int(row["version"])
                for row in connection.execute("SELECT version FROM schema_migrations")
            }
            for migration in migrations:
                version = int(migration.name.split("_", 1)[0])
                if version in applied:
                    continue
                _apply_migration(connection, version, migration.read_text(encoding="utf-8"))
        finally:
            connection.close()
