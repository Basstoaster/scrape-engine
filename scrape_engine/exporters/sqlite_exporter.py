"""SQLite exporter — creates tables on-the-fly and streams inserts."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


class SQLiteExporter:
    """Writes records to a SQLite database with auto-created schema."""

    def __init__(self, path: str | Path, table: str = "records"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.table = table
        self._conn: sqlite3.Connection | None = None
        self._columns: list[str] | None = None

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self.path))
            self._conn.execute("PRAGMA journal_mode=WAL")
        return self._conn

    def _ensure_table(self, record: dict[str, Any]) -> None:
        if self._columns is not None:
            return
        self._columns = list(record.keys())
        cols = ", ".join(f'"{c}" TEXT' for c in self._columns)
        self._get_conn().execute(
            f'CREATE TABLE IF NOT EXISTS "{self.table}" ({cols})'
        )
        self._get_conn().commit()

    def _add_missing_columns(self, record: dict[str, Any]) -> None:
        for key in record:
            if key not in self._columns:
                self._get_conn().execute(
                    f'ALTER TABLE "{self.table}" ADD COLUMN "{key}" TEXT'
                )
                self._columns.append(key)

    def write_record(self, record: dict[str, Any]) -> None:
        self._ensure_table(record)
        self._add_missing_columns(record)
        # Serialize complex types to JSON strings
        row = {}
        for k, v in record.items():
            if isinstance(v, (list, dict)):
                row[k] = json.dumps(v, ensure_ascii=False, default=str)
            else:
                row[k] = v
        cols = ", ".join(f'"{c}"' for c in row.keys())
        placeholders = ", ".join("?" for _ in row)
        self._get_conn().execute(
            f'INSERT INTO "{self.table}" ({cols}) VALUES ({placeholders})',
            list(row.values()),
        )
        self._get_conn().commit()

    def write_records(self, records: list[dict[str, Any]]) -> None:
        for r in records:
            self.write_record(r)

    def create_table(self, table: str, columns: dict[str, str]) -> None:
        """Create a named table with explicit column types."""
        cols = ", ".join(f'"{c}" {t}' for c, t in columns.items())
        self._get_conn().execute(
            f'CREATE TABLE IF NOT EXISTS "{table}" ({cols})'
        )
        self._get_conn().commit()

    def insert_into(self, table: str, record: dict[str, Any]) -> None:
        """Insert a record into a specific table."""
        row = {}
        for k, v in record.items():
            if isinstance(v, (list, dict)):
                row[k] = json.dumps(v, ensure_ascii=False, default=str)
            else:
                row[k] = v
        cols = ", ".join(f'"{c}"' for c in row.keys())
        placeholders = ", ".join("?" for _ in row)
        self._get_conn().execute(
            f'INSERT INTO "{table}" ({cols}) VALUES ({placeholders})',
            list(row.values()),
        )
        self._get_conn().commit()

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None
            self._columns = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
