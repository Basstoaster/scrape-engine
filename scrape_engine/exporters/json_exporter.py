"""JSON exporter — writes records as a JSON array, streamed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class JSONExporter:
    """Writes records to a JSON file. Buffers and writes on close/flush."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._records: list[dict[str, Any]] = []

    def write_record(self, record: dict[str, Any]) -> None:
        self._records.append(record)

    def write_records(self, records: list[dict[str, Any]]) -> None:
        self._records.extend(records)

    def flush(self) -> None:
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self._records, f, indent=2, ensure_ascii=False, default=str)

    def close(self) -> None:
        self.flush()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
