"""Atomic checkpoint persistence and deduplicated record storage."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from core.validator import validate_record

logger = logging.getLogger(__name__)


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Write text atomically to `path` via a temporary file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write binary content atomically to `path`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


@dataclass
class ScraperState:
    """Persistent checkpoint state stored in `scraper_state.json`."""

    start_url: str
    current_page_url: Optional[str] = None
    next_page_url: Optional[str] = None
    completed_pages: list[str] = field(default_factory=list)
    scraped_item_ids: list[str] = field(default_factory=list)
    image_urls: dict[str, str] = field(default_factory=dict)
    malformed_count: int = 0
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_url": self.start_url,
            "current_page_url": self.current_page_url,
            "next_page_url": self.next_page_url,
            "completed_pages": list(self.completed_pages),
            "scraped_item_ids": list(self.scraped_item_ids),
            "image_urls": dict(self.image_urls),
            "malformed_count": self.malformed_count,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], default_start_url: str) -> "ScraperState":
        return cls(
            start_url=str(data.get("start_url") or default_start_url),
            current_page_url=data.get("current_page_url"),
            next_page_url=data.get("next_page_url"),
            completed_pages=list(dict.fromkeys(data.get("completed_pages") or [])),
            scraped_item_ids=list(dict.fromkeys(data.get("scraped_item_ids") or [])),
            image_urls=dict(data.get("image_urls") or {}),
            malformed_count=int(data.get("malformed_count") or 0),
            updated_at=str(data.get("updated_at") or datetime.now(timezone.utc).isoformat()),
        )


class CheckpointManager:
    """Manages loading, saving, and resetting `scraper_state.json` and partial JSON records."""

    def __init__(self, state_path: Path, records_path: Path) -> None:
        self.state_path = Path(state_path)
        self.records_path = Path(records_path)

    def load_state(self, start_url: str) -> ScraperState:
        """Load existing checkpoint state, or initialize a fresh state."""
        if not self.state_path.exists():
            return ScraperState(start_url=start_url, current_page_url=start_url)

        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
            state = ScraperState.from_dict(raw, default_start_url=start_url)
            logger.info(
                "Loaded checkpoint from %s (%d completed pages, %d scraped items)",
                self.state_path,
                len(state.completed_pages),
                len(state.scraped_item_ids),
            )
            return state
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("Failed to parse checkpoint %s (%s); starting fresh", self.state_path, exc)
            return ScraperState(start_url=start_url, current_page_url=start_url)

    def save_state(self, state: ScraperState) -> None:
        """Atomically persist checkpoint state to `scraper_state.json`."""
        state.updated_at = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(state.to_dict(), indent=2, ensure_ascii=False)
        atomic_write_text(self.state_path, payload)

    def load_records(self) -> list[dict[str, Any]]:
        """Load previously validated records from JSON, deduplicating by `item_id`."""
        if not self.records_path.exists():
            return []

        try:
            raw = json.loads(self.records_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to read existing records %s (%s); starting empty", self.records_path, exc)
            return []

        if not isinstance(raw, list):
            logger.warning("Existing records file %s is not a JSON list; starting empty", self.records_path)
            return []

        deduped: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for item in raw:
            is_valid, errors = validate_record(item)
            if not is_valid:
                logger.warning("Ignoring invalid persisted record during resume: %s", "; ".join(errors))
                continue
            item_id = item["item_id"]
            if item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            deduped.append(item)

        return deduped

    def reset(self) -> None:
        """Remove existing checkpoint state file if present."""
        if self.state_path.exists():
            self.state_path.unlink()
            logger.info("Removed checkpoint file %s", self.state_path)
