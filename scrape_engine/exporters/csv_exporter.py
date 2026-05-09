"""CSV exporter — streams records to disk."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any


class CSVExporter:
    """Writes records to a CSV file incrementally."""

    def __init__(self, path: str | Path, fieldnames: list[str] | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fieldnames = fieldnames
        self._file = None
        self._writer: csv.DictWriter | None = None

    def _ensure_writer(self, record: dict[str, Any]) -> None:
        if self._writer is not None:
            return
        if self.fieldnames is None:
            self.fieldnames = list(record.keys())
        self._file = open(self.path, "w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(
            self._file, fieldnames=self.fieldnames, extrasaction="ignore"
        )
        self._writer.writeheader()

    def write_record(self, record: dict[str, Any]) -> None:
        self._ensure_writer(record)
        # Flatten lists/dicts to strings for CSV
        flat = {}
        for k, v in record.items():
            if isinstance(v, (list, dict)):
                flat[k] = str(v)
            else:
                flat[k] = v
        self._writer.writerow(flat)
        self._file.flush()

    def write_records(self, records: list[dict[str, Any]]) -> None:
        for r in records:
            self.write_record(r)

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None
            self._writer = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
