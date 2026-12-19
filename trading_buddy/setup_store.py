from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path


class SetupStore:
    """Small local canonical setup store with atomic replacement and stable IDs."""
    def __init__(self, path: str | Path = "active_setups.json"):
        self.path = Path(path)
        self._lock = threading.RLock()

    def list(self) -> list[dict]:
        with self._lock:
            if not self.path.exists():
                return []
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"Invalid setup store {self.path}: {exc}") from exc
            if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
                raise ValueError(f"Setup store {self.path} must contain a JSON list of setup objects")
            return value

    def upsert(self, setup: dict) -> None:
        if not setup.get("setup_id"):
            raise ValueError("setup_id is required")
        with self._lock:
            setups = self.list()
            for index, current in enumerate(setups):
                if current.get("setup_id") == setup["setup_id"]:
                    setups[index] = setup
                    break
            else:
                setups.append(setup)
            self._write(setups)

    def update_all(self, setups: list[dict]) -> None:
        with self._lock:
            self._write(setups)

    def _write(self, setups: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=f".{self.path.name}.", dir=self.path.parent, text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(setups, handle, indent=2, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
