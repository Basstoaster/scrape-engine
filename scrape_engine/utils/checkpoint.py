"""Checkpoint support for resume-from-failure."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class Checkpoint:
    """Persists scrape progress to a JSON file for crash recovery."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.discovered_urls: list[str] = []
        self.completed_urls: list[str] = []
        self.failed_urls: list[str] = []
        self.data_so_far: list[dict[str, Any]] = []

    def exists(self) -> bool:
        return self.path.exists()

    def load(self) -> None:
        """Load checkpoint from disk."""
        if not self.path.exists():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.discovered_urls = data.get("discovered_urls", [])
        self.completed_urls = data.get("completed_urls", [])
        self.failed_urls = data.get("failed_urls", [])
        self.data_so_far = data.get("data_so_far", [])

    def save(self) -> None:
        """Save checkpoint to disk."""
        data = {
            "discovered_urls": self.discovered_urls,
            "completed_urls": self.completed_urls,
            "failed_urls": self.failed_urls,
            "data_so_far": self.data_so_far,
        }
        self.path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )

    def mark_completed(self, url: str, record: dict[str, Any]) -> None:
        self.completed_urls.append(url)
        self.data_so_far.append(record)

    def mark_failed(self, url: str) -> None:
        self.failed_urls.append(url)

    def pending_urls(self) -> list[str]:
        """URLs discovered but not yet completed or failed."""
        done = set(self.completed_urls) | set(self.failed_urls)
        return [u for u in self.discovered_urls if u not in done]

    def clear(self) -> None:
        """Delete checkpoint file."""
        if self.path.exists():
            self.path.unlink()
        self.discovered_urls = []
        self.completed_urls = []
        self.failed_urls = []
        self.data_so_far = []
