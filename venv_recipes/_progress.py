"""Report measured work on stderr without affecting validation or command output."""

from __future__ import annotations

import os
import shutil
import sys
import time
from collections.abc import Callable
from importlib import import_module
from types import TracebackType
from typing import TYPE_CHECKING, NamedTuple

from ._sdk_tree import MIB

if TYPE_CHECKING:
    from ._terminal import Display

CHECK_HASH = "Check SHA-256"
CHECK_FILES = "Check files"


def size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < MIB:
        return f"{n / 1024:.1f} KiB"
    if n < 1024 * MIB:
        return f"{n / MIB:.1f} MiB"
    return f"{n / (1024 * MIB):.1f} GiB"


class Phase(NamedTuple):
    label: str
    total: int
    unit: str

    def continues(self, previous: Phase) -> bool:
        """A late total fills in a counter. Replacing a known total resets it."""
        return (
            bool(self.unit)
            and self.unit == previous.unit
            and self.label == previous.label
            and previous.total in (0, self.total)
        )


class Progress:
    """Track verified outcomes separately from the active phase's counter."""

    def __init__(
        self, default: str = "auto", *, name: str = "", host: str = ""
    ) -> None:
        self.stream = sys.stderr
        self.mode = os.environ.get("VENV_RECIPES_PROGRESS", default)
        try:
            self.enabled = bool(
                self.stream
                and self.mode != "off"
                and os.environ.get("TERM") != "dumb"
                and self.stream.isatty()
            )
        except (AttributeError, OSError, ValueError):
            self.enabled = False
        self.name = name
        self.host = host
        self.version = ""
        self.origin = ""
        self.selected = False
        self.done: tuple[tuple[str, str], ...] = ()
        self.offset: int | None = None
        self.phase = Phase("", 0, "")
        self.current = self.width = 0
        self.file_bytes = 0
        self.sdk_bytes: int | None = None
        self.last = 0.0
        self.display: Display | None = None

    def __enter__(self) -> Progress:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close(exc)

    def install(self, version: str, origin: str) -> None:
        self.version = version
        self.origin = origin

    def retry(self, delay: float) -> None:
        # A retry may fail before transfer() receives a new starting offset.
        # Only a full restart discards the previous transfer's progress.
        if not delay:
            self.offset = None
        partial = self.current if self.offset is not None else 0
        total = self.phase.total if self.offset is not None else 0
        self.done = ()
        message = f"Retrying in {delay:g}s" if delay else "Restarting download"
        self.update(message, partial, total, "bytes" if partial else "", retry_in=delay)

    def transfer(self, offset: int) -> None:
        self.done = ()
        self.offset = offset

    def received(self, length: int, *, local: bool = False) -> None:
        label = "Read archive" if local else "Read cache"
        if self.offset is not None:
            label = "Download"
        detail = size(length)
        if self.offset:
            detail += f"    Resumed at {size(self.offset)}"
        self.offset = None
        self.done = ((label, detail),)

    def verified(self) -> None:
        if not self.done:
            self.received(self.current)
        self.done += ((CHECK_HASH, f"Matches {self.origin}"),)

    def extracted(self) -> None:
        # Reuse the measured size for this installation's verification only.
        self.sdk_bytes = self.file_bytes
        self.done += (("Extract", f"{self.current} files"),)

    def _open(self) -> None:
        if self.mode not in ("auto", "ansi-footer", "ascii", "dark", "light"):
            return
        try:
            api = import_module("ansi_footer")
            from ._terminal import Display
        except ImportError:
            return

        display = Display(api, self)
        if display.footer.supports_live_rendering:
            self.display = display

    def update(
        self,
        label: str,
        current: int = 0,
        total: int = 0,
        unit: str = "",
        *,
        retry_in: float = 0,
        file_bytes: int = 0,
    ) -> None:
        if not self.enabled:
            return
        # An unexpected extra file must still reach the integrity check.
        if current > total:
            total = 0
        previous = self.phase
        self.phase = Phase(label, total, unit)
        self.current = current
        self.file_bytes = file_bytes
        try:
            if not previous.label:
                self._open()
            if self.display is not None:
                self.display.update(self, previous, retry_in)
            else:
                now = time.monotonic()
                if (
                    previous != self.phase
                    or now - self.last >= 0.15
                    or (total and current == total)
                ):
                    self.last = now
                    self._plain(label, current, total, unit)
        except Exception:
            self.close(broken=True)

    def _plain(self, label: str, current: int, total: int, unit: str) -> None:
        counter = f"{current}/{total}" if total else str(current)
        text = f"{label}  {counter} {unit}" if unit else label
        if unit == "bytes":
            text = f"{label}  {size(current)}" + (f" / {size(total)}" if total else "")
        columns = max(1, shutil.get_terminal_size().columns - 1)
        text = text[:columns]
        self.stream.write("\r" + text.ljust(min(self.width, columns)))
        self.stream.flush()
        self.width = len(text)

    def close(
        self, error: BaseException | None = None, *, broken: bool = False
    ) -> None:
        if not self.enabled:
            return
        self.enabled = False
        try:
            if self.display is not None:
                self.display.close(self, error, broken)
            elif self.width:
                self.stream.write("\r" + " " * self.width + "\r")
                self.stream.flush()
        except Exception:
            # UI failures must never hide a download or verification failure.
            pass


def byte_counter(
    progress: Progress | None,
    label: str,
    total: int | None,
    *,
    start: int = 0,
    defer: bool = False,
) -> Callable[[int], None] | None:
    """Keep offsets in bytes until presentation. Avoid UI imports on warm launches."""
    if progress is None or not progress.enabled:
        return None
    show_after = time.monotonic() + 0.2 if defer else None

    def update(position: int) -> None:
        if show_after is not None and time.monotonic() < show_after:
            return
        progress.update(label, position, total or 0, "bytes")

    update(start)
    return update
