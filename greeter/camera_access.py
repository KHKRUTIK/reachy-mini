"""Serialize reads of the SDK's shared camera sink."""
from __future__ import annotations

import threading
from typing import Callable, Generic, TypeVar

Frame = TypeVar("Frame")


class CameraAccess(Generic[Frame]):
    def __init__(self, read: Callable[[], Frame | None]) -> None:
        self._read = read
        self._lock = threading.Lock()

    def read(self) -> Frame | None:
        """Normal greeter capture; do not contend with an active preview pull."""
        with self._lock:
            return self._read()

    def try_read(self) -> Frame | None:
        """Preview skips a frame rather than queueing behind another camera read."""
        if not self._lock.acquire(blocking=False):
            return None
        try:
            return self._read()
        finally:
            self._lock.release()
