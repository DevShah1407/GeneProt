from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from geneprot.db import Database, _apply_migration


def test_migration_rechecks_version_after_acquiring_write_lock(tmp_path: Path) -> None:
    path = tmp_path / "concurrent.sqlite3"
    with (
        sqlite3.connect(path, isolation_level=None) as first,
        sqlite3.connect(path, isolation_level=None) as second,
    ):
        first.execute(
            "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT)"
        )
        script = "CREATE TABLE runs (id TEXT); ALTER TABLE runs ADD COLUMN sample TEXT;"
        _apply_migration(first, 1, script)
        _apply_migration(second, 1, script)
        assert second.execute("SELECT version FROM schema_migrations").fetchall() == [(1,)]
        assert [row[1] for row in second.execute("PRAGMA table_info(runs)")] == ["id", "sample"]


def test_failed_schema_migration_rolls_back_schema_and_version(tmp_path: Path) -> None:
    connection = sqlite3.connect(tmp_path / "rollback.sqlite3", isolation_level=None)
    connection.execute(
        "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    with pytest.raises(sqlite3.OperationalError):
        _apply_migration(
            connection,
            99,
            "CREATE TABLE should_rollback (id INTEGER); INSERT INTO non_existent_table VALUES (1);",
        )
    assert (
        connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name = 'should_rollback'"
        ).fetchone()[0]
        == 0
    )
    assert connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 0
    connection.close()


def test_upgrade_from_original_schema_preserves_interaction_evidence(tmp_path: Path) -> None:
    database_path = tmp_path / "upgrade.sqlite3"
    migration_root = Path(__file__).parents[1] / "geneprot" / "migrations"
    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(
        "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    for version in range(1, 5):
        path = next(migration_root.glob(f"{version:03d}_*.sql"))
        connection.executescript(path.read_text(encoding="utf-8"))
        connection.execute(
            "INSERT INTO schema_migrations VALUES (?, '2026-09-22T00:00:00Z')", (version,)
        )
    connection.execute(
        "INSERT INTO runs "
        "(id, source_state, status, display_name, scientific_profile, engine_version, "
        "created_at, updated_at) "
        "VALUES ('prior-run', 'live_run', 'completed', 'Prior', 'notebook-v2-compat', "
        "'geneprot-0.2.0', '2026-09-22T00:00:00Z', '2026-09-22T00:00:00Z')"
    )
    connection.execute(
        "INSERT INTO interaction_records "
        "(id, run_id, gene, drug_name, interaction_score, interaction_types_json, "
        "sources_json, source_state) "
        "VALUES ('prior-evidence', 'prior-run', 'IDH1', 'IVOSIDENIB', 2.0, "
        "'[\"inhibitor\"]', '[\"MOCK prior source\"]', 'live_run')"
    )
    connection.commit()
    connection.close()

    database = Database(database_path)
    upgraded = database.connect()
    try:
        retained = upgraded.execute(
            "SELECT id, gene, sources_json FROM interaction_records WHERE run_id = 'prior-run'"
        ).fetchone()
        versions = [
            row["version"]
            for row in upgraded.execute("SELECT version FROM schema_migrations ORDER BY version")
        ]
        demo_table = upgraded.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'demo_sessions'"
        ).fetchone()
    finally:
        upgraded.close()
    assert dict(retained) == {
        "id": "prior-evidence",
        "gene": "IDH1",
        "sources_json": '["MOCK prior source"]',
    }
    assert versions == [1, 2, 3, 4, 5, 6, 7, 8]
    assert demo_table["name"] == "demo_sessions"
