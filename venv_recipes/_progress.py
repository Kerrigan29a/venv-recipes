"""One interactive status line for transfers and checks. Never write to stdout."""

from __future__ import annotations

import os
import shutil
import sys
import time
from collections.abc import Callable
from importlib import import_module
from types import ModuleType
from typing import Any

from ._sdk_tree import MIB


class Progress:
    """Load the terminal renderer only when a visible operation starts."""

    def __init__(self, default: str = "ansi-footer") -> None:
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
        self.label = ""
        self.total = 0
        self.last = 0.0
        self.width = 0
        self.api: ModuleType | None = None
        self.footer: Any = None
        self.slot: Any = None
        self.widget: Any = None

    def _open(self) -> None:
        # Never resolve an optional renderer by an arbitrary environment path.
        if self.mode == "ansi-footer":
            try:
                api = import_module("ansi_footer")
            except ImportError:
                return
            footer = api.Footer(stream=self.stream)
            if not footer.supports_live_rendering:
                return
            self.api = api
            self.footer = footer
            self.slot = self.footer.add(api.Slot())

    def update(
        self, label: str, current: int = 0, total: int = 0, unit: str = ""
    ) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        changed = (label, total) != (self.label, self.total)
        if not changed and now - self.last < 0.15 and not (total and current == total):
            return
        self.last = now
        try:
            if not self.label:
                self._open()
            self.label = label
            self.total = total
            counter = f"{current}/{total}" if total else str(current)
            text = f"{label}  {counter} {unit}" if unit else label
            if self.api is None:
                columns = max(1, shutil.get_terminal_size().columns - 1)
                text = text[:columns]
                self.stream.write("\r" + text.ljust(min(self.width, columns)))
                self.stream.flush()
                self.width = len(text)
                return
            if total:
                if changed:
                    self.widget = self.slot.set(
                        self.api.Progress(
                            label=label, total=total, unit=unit, show_percent=True
                        )
                    )
                self.widget.update(min(current, total))
            elif changed:
                self.widget = self.slot.set(self.api.Status(text))
            else:
                self.widget.update(text)
            self.footer.render()
        except Exception:
            # Only presentation errors are contained. The caller owns validation.
            self.close()

    def close(self) -> None:
        if not self.enabled:
            return
        self.enabled = False
        try:
            if self.footer is not None:
                self.footer.finish()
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
    """Adapt absolute byte offsets to a bar or an open-ended counter."""
    if progress is None or not progress.enabled:
        return None
    size = total or 0
    scale, unit = (MIB, "MiB") if size >= MIB else (1, "bytes")
    steps = (size + scale - 1) // scale
    # Most warm launches finish before loading a renderer would be worthwhile.
    show_after = time.monotonic() + 0.2 if defer else None

    def update(position: int) -> None:
        if show_after is not None and time.monotonic() < show_after:
            return
        current = steps if size and position == size else position // scale
        progress.update(label, current, steps, unit)

    update(start)
    return update
