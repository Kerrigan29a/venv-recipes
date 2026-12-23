"""Show interactive work on stderr without changing validation or command output."""

from __future__ import annotations

import os
import shutil
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from types import ModuleType, TracebackType
from typing import TYPE_CHECKING, Any

from ._sdk_tree import MIB

if TYPE_CHECKING:
    from ._terminal import Live

CHECK_HASH = "Check SHA-256"
CHECK_FILES = "Check files"
_STEPS = ("Download", CHECK_HASH, "Extract", CHECK_FILES)


def size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < MIB:
        return f"{n / 1024:.1f} KiB"
    return f"{n / MIB:.1f} MiB"


@dataclass
class _Bytes:
    """An ansi-footer widget. The bar uses bytes, the text uses readable units."""

    label: str
    current: int
    total: int
    detail: str = ""

    def view(
        self, columns: int, style: Any, *, animation_step: int | None = None
    ) -> list[str]:
        complete = self.current == self.total
        percent = min(99, (100 * self.current + self.total // 2) // self.total)
        suffix = f"  {100 if complete else percent:3}%"
        if columns < len(self.label) + 14:
            return [(suffix.strip() + "  " + self.label)[:columns]]
        label = self.label.ljust(13) if columns >= 46 else self.label
        frames = style.status.running
        marker = frames[(animation_step or 0) % len(frames)].render()
        # Allocate stable columns across updates, including the first rate sample.
        scale, unit = (MIB, "MiB") if self.total >= MIB else (1024, "KiB")
        if self.total < 1024:
            count_text, limit = str(self.current), str(self.total)
            unit = "B"
        else:
            count_text, limit = (
                f"{self.current / scale:.1f}",
                f"{self.total / scale:.1f}",
            )
        amount = f"  {count_text:>{len(limit)}}/{limit} {unit}"
        if len(label + suffix + amount) + 13 <= columns:
            suffix = amount + suffix
        if self.detail and len(label + suffix) + 28 <= columns:
            suffix = f"  {self.detail:>12}" + suffix
        width = columns - len(label) - len(suffix) - 4
        cells = style.progress
        count = (width * self.current + self.total - 1) // self.total
        if not complete:
            count = min(count, width - 1)
        head = int(count > 0 and not complete)
        bar = cells.filled.repeat(count - head) + cells.head.repeat(head)
        bar += cells.empty.repeat(width - count)
        return [f"{marker} {label}  {bar}{suffix}"]


class Progress:
    """One coordinator owns the footer. Installing, checking and launching share it."""

    def __init__(
        self, default: str = "ansi-footer", *, name: str = "", host: str = ""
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
        except (OSError, ValueError):
            self.enabled = False
        self.name = name
        self.host = host
        self.version = ""
        self.phase = ("", 0, "", False)
        self.current = self.width = 0
        self.last = 0.0
        self.done: tuple[tuple[str, str], ...] = ()
        self.origin = ""
        self.selected = False
        self.transfer_start: tuple[int, float] | None = None
        self.api: ModuleType | None = None
        self.live: Live | None = None
        self.owns_writer = False
        self.root: Any = None
        self.group: Any = None
        self.active: Any = None
        self.rows: list[Any] = []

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
        partial = self.current if self.transfer_start else 0
        self.done = ()
        self.transfer_start = None
        message = f"Retrying in {delay:g}s" if delay else "Restarting download"
        if partial and delay:
            message += f"    {size(partial)} received"
        self.update(message)

    def transfer(self, offset: int) -> None:
        self.done = ()
        if self.enabled:
            self.transfer_start = offset, time.monotonic()

    def received(self, length: int, *, local: bool = False) -> None:
        offset = self.transfer_start and self.transfer_start[0]
        label = "Read archive" if local else "Read cache"
        if self.transfer_start:
            label = "Download"
        self.transfer_start = None
        detail = size(length) + (f"    Resumed at {size(offset)}" if offset else "")
        self.done = ((label, detail),)

    def verified(self) -> None:
        if not self.done:
            self.received(self.current)
        self.done += ((CHECK_HASH, f"Matches {self.origin}"),)

    def extracted(self) -> None:
        self.done += (("Extract", f"{self.current} files"),)

    def _open(self) -> None:
        if self.mode not in ("ansi-footer", "ascii", "dark", "light"):
            return
        try:
            api = import_module("ansi_footer")
        except ImportError:
            return
        style = api.DEFAULT_STYLE
        try:
            encoding = self.stream.encoding
            if isinstance(encoding, str):
                "⠋✓".encode(encoding)
            ascii_only = False
        except UnicodeEncodeError:
            ascii_only = True
        if self.mode == "ascii" or ascii_only:
            style = api.ASCIIStyle()
        elif self.mode in ("dark", "light") and not os.getenv("NO_COLOR"):
            style = api.DarkStyle() if self.mode == "dark" else api.LightStyle()
        footer = api.Footer(stream=self.stream, style=style, clear_on_exit=False)
        if footer.supports_live_rendering:
            from ._terminal import Live

            self.owns_writer = True
            self.attach(api, Live(footer), footer.add(api.Slot()))

    def attach(self, api: ModuleType, live: Live, slot: Any) -> None:
        """A larger task can supply a slot in its own running footer."""
        self.api = api
        self.live = live
        self.root = slot
        self.group = api.Group("", show_marker=False)
        self.rows = [self.group.add(api.Slot()) for _ in _STEPS]

    def _detail(self, now: float) -> str:
        if self.transfer_start is None:
            return ""
        offset, started = self.transfer_start
        elapsed = now - started
        if elapsed < 0.3 or self.current <= offset:
            return "-- MiB/s"
        return size(int((self.current - offset) / elapsed)) + "/s"

    def update(
        self, label: str, current: int = 0, total: int = 0, unit: str = ""
    ) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        known = 0 < total and current <= total
        phase = (label, total, unit, known)
        first = not self.phase[0]
        self.current = current
        refresh = (
            phase != self.phase
            or now - self.last >= 0.15
            or (known and current == total)
        )
        if not refresh and self.live is None:
            return
        if refresh:
            self.last = now
        try:
            if first and self.api is None:
                self._open()
            self.phase = phase
            counter = f"{current}/{total}" if total else str(current)
            text = f"{label}  {counter} {unit}" if unit else label
            if unit == "bytes":
                text = f"{label}  {size(current)}" + (
                    f" / {size(total)}" if total else ""
                )
            if self.api is None or self.live is None:
                columns = max(1, shutil.get_terminal_size().columns - 1)
                text = text[:columns]
                self.stream.write("\r" + text.ljust(min(self.width, columns)))
                self.stream.flush()
                self.width = len(text)
                return
            if not known and unit == "bytes" and self.transfer_start:
                text += f"    {self._detail(now)}"
            if not refresh:
                # Throttle layout work only. A read might block after this sample.
                with self.live.lock:
                    if isinstance(self.active, _Bytes):
                        self.active.current = current
                        self.active.detail = self._detail(now)
                    else:
                        self.active.update(current if known else text)
                return
            if known and unit == "bytes":
                active = _Bytes(label, current, total, self._detail(now))
            elif known:
                active = self.api.Progress(
                    label=label,
                    total=total,
                    current=current,
                    unit=unit,
                    show_elapsed=False,
                    show_eta=False,
                    show_percent=True,
                )
            else:
                active = self.api.Status(text, show_elapsed=False)
            with self.live.lock:
                self.active = active
                self._layout(self.api, active)
            if first and self.owns_writer:
                self.live.start()
        except Exception:
            self.close(broken=True)

    def _layout(self, api: ModuleType, active: Any, *, final: bool = False) -> None:
        try:
            geometry = os.get_terminal_size(self.stream.fileno())
        except (OSError, TypeError, ValueError):
            geometry = shutil.get_terminal_size()
        width, height = (
            shutil.get_terminal_size(geometry)
            if "COLUMNS" in os.environ or "LINES" in os.environ
            else geometry
        )
        expanded = self.name and self.origin and height >= 7 and width >= 44
        if not self.name or height < 4 or width < 24:
            self.root.set(active)
        else:
            title = f"{self.name} {self.version}".rstrip()
            if len(title + self.host) + 14 <= width:
                title += "    " + self.host
            self.group.update(title)
            self.root.set(self.group)
            done = self.done if expanded else ()
            for i, slot in enumerate(self.rows):
                if i < len(done):
                    label, detail = done[i]
                    row = slot.set(
                        api.Status(f"{label:<15}{detail}", show_elapsed=False)
                    )
                    row.finish_as_success()
                elif i == len(done):
                    slot.set(active)
                elif expanded and not final:
                    slot.set(api.Text("  " + _STEPS[i], show_elapsed=False))
                else:
                    slot.clear()

    def _summary(self, error: BaseException | None) -> None:
        # Keep a result only for new installs. A count alone never means success.
        self.root.clear()
        if not self.origin or self.api is None or (error is None and not self.selected):
            return
        message = (
            self.phase[0]
            if error is not None
            else f"{CHECK_FILES:<15}{self.current} verified"
        )
        result = self.api.Status(message, show_elapsed=False)
        self._layout(self.api, result, final=True)
        if isinstance(error, KeyboardInterrupt):
            result.finish_as_interrupted()
            self.group.finish_as_interrupted()
        elif error is not None:
            result.finish_as_failure()
            self.group.finish_as_failure()
        else:
            result.finish_as_success()
            self.group.finish_as_success()

    def close(
        self, error: BaseException | None = None, *, broken: bool = False
    ) -> None:
        if not self.enabled:
            return
        self.enabled = False
        try:
            if self.live is not None:
                try:
                    with self.live.lock:
                        if broken:
                            self.root.clear()
                        else:
                            self._summary(error)
                finally:
                    if self.owns_writer:
                        self.live.close()
            elif self.width:
                self.stream.write("\r" + " " * self.width + "\r")
                self.stream.flush()
        except Exception:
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
