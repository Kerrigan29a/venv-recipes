"""A single terminal writer for a live footer and its ordinary messages."""

from __future__ import annotations

import sys
from contextlib import suppress
from queue import Empty, SimpleQueue
from threading import TIMEOUT_MAX, Event, RLock, Thread
from time import monotonic
from typing import Any, TextIO


class Live:
    """Refresh the latest widget tree. Queue lines, never individual counters."""

    def __init__(self, footer: Any, interval: float = 0.1) -> None:
        if not 0 < interval <= TIMEOUT_MAX:
            raise ValueError("The refresh interval is outside the supported range")
        self.footer = footer
        self.interval = interval
        self.lock = RLock()
        self._messages: SimpleQueue[tuple[TextIO, str] | None] = SimpleQueue()
        self._ready = Event()
        self._thread = Thread(target=self._refresh, name="venv-recipes-ui", daemon=True)
        self._closing = False

    def start(self) -> None:
        """The coordinator starts the writer after setting up the first frame."""
        with self.lock:
            if self._closing:
                raise RuntimeError("The terminal writer is closed")
            if self._thread.ident is None:
                self._thread.start()
        self._ready.wait()

    def message(self, text: str, *, file: TextIO | None = None) -> None:
        """Send a complete line to the same writer, even for the other stream."""
        with self.lock:
            if self._closing or self._thread.ident is None:
                raise RuntimeError("The terminal writer is not running")
            self._messages.put((sys.stderr if file is None else file, text))

    def _refresh(self) -> None:
        deadline = monotonic()
        drawing = True
        try:
            while True:
                if drawing and monotonic() >= deadline:
                    with self.lock:
                        try:
                            self.footer.render()
                        except Exception:
                            # Keep delivering messages after a presentation failure.
                            drawing = False
                            with suppress(Exception):
                                self.footer.clear()
                    self._ready.set()
                    deadline += self.interval
                    if deadline <= monotonic():
                        deadline = monotonic() + self.interval
                timeout = max(0.0, deadline - monotonic()) if drawing else None
                try:
                    line = self._messages.get(timeout=timeout)
                except Empty:
                    continue
                if line is None:
                    return
                stream, text = line
                with suppress(OSError, ValueError):
                    print(text, file=stream, flush=True)
        finally:
            self._ready.set()
            with suppress(Exception):
                self.footer.finish()

    def close(self) -> None:
        """Drain queued lines, restore the terminal and return before exec."""
        with self.lock:
            if self._closing:
                return
            self._closing = True
            self._messages.put(None)
        # Never join while holding a lock that the writer may need.
        if self._thread.ident is not None:
            self._thread.join()
        else:
            with suppress(Exception):
                self.footer.finish()
