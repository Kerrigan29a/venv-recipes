"""Best-effort, interactive progress for SDK preparation. Never write to stdout."""

from __future__ import annotations

import os
import shutil
import sys
import time
from importlib import import_module
from types import ModuleType
from typing import Any


class Progress:
    """Use plain terminal output unless the user opts into a trusted renderer."""

    def __init__(self) -> None:
        self.stream = sys.stderr
        self.mode = os.environ.get("WHEEL_RECIPES_PROGRESS", "plain")
        self.enabled = bool(
            self.stream
            and self.stream.isatty()
            and self.mode != "off"
            and os.environ.get("TERM") != "dumb"
        )
        self.label = ""
        self.last = 0.0
        self.width = 0
        self.api: ModuleType | None = None
        self.footer: Any = None
        self.slot: Any = None
        self.widget: Any = None

    def _open(self) -> None:
        # Never resolve an optional renderer by an arbitrary environment path.
        if self.mode == "ansi-footer" and sys.version_info >= (3, 12):
            try:
                api = import_module("ansi_footer")
            except ImportError:
                return
            self.api = api
            self.footer = api.Footer(stream=self.stream)
            self.slot = self.footer.add(api.Slot())

    def update(
        self, label: str, current: int = 0, total: int = 0, unit: str = ""
    ) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        changed = label != self.label
        if not changed and now - self.last < 0.15 and current != total:
            return
        self.last = now
        try:
            if not self.label:
                self._open()
            self.label = label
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
            self.enabled = False

    def close(self) -> None:
        try:
            if self.footer is not None:
                self.footer.finish()
            elif self.width:
                self.stream.write("\r" + " " * self.width + "\r")
                self.stream.flush()
        except Exception:
            pass
