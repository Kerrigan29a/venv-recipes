"""Adapt manager events to the public ansi-footer widgets and refresh loop."""

from __future__ import annotations

import os
import time
from contextlib import ExitStack
from dataclasses import dataclass, replace
from types import ModuleType
from typing import Any

from ._progress import CHECK_FILES, CHECK_HASH, Progress

_STEPS = ("Download", CHECK_HASH, "Extract", CHECK_FILES)
_RESULT = max(map(len, _STEPS)) + 2


def _style(api: ModuleType, task: Progress) -> Any:
    encoding = getattr(task.stream, "encoding", None)
    if isinstance(encoding, str):
        try:
            "⠋✓•".encode(encoding)
        except (LookupError, UnicodeEncodeError):
            return api.ASCIIStyle()
    if task.mode == "ascii":
        return api.ASCIIStyle()
    if os.getenv("NO_COLOR"):
        return api.DEFAULT_STYLE
    # Reading an OSC reply here could consume input meant for the launched tool.
    if task.mode == "light":
        return api.LightStyle()
    return api.DarkStyle()


@dataclass(frozen=True)
class _Pending:
    """Only the dot inherits the tree color. All step labels are plain ASCII."""

    label: str

    def view(
        self, columns: int, style: Any, *, animation_step: int | None = None
    ) -> list[str]:
        branch = style.tree.branch
        symbol = "o" if branch.text.isascii() else "•"
        marker = replace(branch, text=symbol).render()
        return [marker + (" " + self.label)[: columns - 1]] if columns > 0 else []


class _Retry:
    """Freeze the transfer while the retry deadline counts down."""

    def __init__(self, api: ModuleType, current: int, total: int, delay: float) -> None:
        self.api = api
        self.until = time.monotonic() + delay
        self.paused = api.Progress(
            label="Download",
            current=current,
            total=total or None,
            scale_bytes=True,
            show_percent=True,
            show_elapsed=False,
            show_eta=False,
        )

    def view(
        self, columns: int, style: Any, *, animation_step: int | None = None
    ) -> list[str]:
        left = self.until - time.monotonic()
        text = f"Retry {self.api.format_eta(left)}" if left > 0 else "Reconnecting"
        if columns < 40:
            status = self.api.Status(text, show_elapsed=False)
            return list(status.view(columns, style, animation_step=animation_step))
        suffix = f"  {text:>14}"
        (line,) = self.paused.view(
            columns - len(suffix), style, animation_step=animation_step
        )
        return [line + suffix]


class Display:
    """Keep one meter per attempt. ansi-footer owns all terminal writes."""

    def __init__(self, api: ModuleType, task: Progress) -> None:
        self.api = api
        self.stack = ExitStack()
        self.footer = api.Footer(
            stream=task.stream,
            style=_style(api, task),
            layout=self.layout,
            clear_on_exit=False,
        )
        self.active: Any = None
        self.group: Any = None
        self.rows: list[Any] = []
        self.keep = False

    def layout(self, columns: int, available_rows: int | None) -> Any:
        if available_rows is None:
            return self.group if self.keep else None
        if not available_rows:
            return None
        if self.group is not None and columns >= 44 and available_rows >= 5:
            return self.group
        return self.active

    def update(
        self, task: Progress, previous: tuple[str, int, str], retry_in: float
    ) -> None:
        label, total, unit = task.phase
        old_label, old_total, old_unit = previous
        if (
            unit
            and not retry_in
            and (label, unit) == (old_label, old_unit)
            and (total == old_total or not old_total)
        ):
            if total != old_total:
                self.active.set_total(total)
            self.active.update(task.current)
            return

        if retry_in:
            active = _Retry(self.api, task.current, total, retry_in)
        elif unit:
            transfer = label in ("Download", "Resume")
            active = self.api.Progress(
                label="Download" if transfer else label,
                total=total or None,
                current=task.current,
                unit="" if unit == "bytes" else unit,
                scale_bytes=unit == "bytes",
                show_percent=True,
                show_elapsed=False,
                show_rate=True,
                show_eta=transfer,
            )
        else:
            active = self.api.Status(label, show_elapsed=not task.origin)
        self._show(task, active)
        if not old_label:
            self.stack.enter_context(self.footer)
            self.stack.enter_context(self.api.auto_refresh(self.footer))

    def _show(self, task: Progress, active: Any, *, final: bool = False) -> None:
        self.active = active
        if not task.origin or not task.name:
            return
        if self.group is None:
            title = f"{task.name} {task.version}".rstrip()
            if task.host:
                # The tree prefix and the status marker take two cells each.
                title = title.ljust(max(_RESULT + 4, len(title) + 2)) + task.host
            self.group = self.api.Group(title, show_marker=False)
            self.rows = [self.group.add(self.api.Slot()) for _ in _STEPS]
        for i, row in enumerate(self.rows):
            if i < len(task.done):
                label, detail = task.done[i]
                result = self.api.Status(
                    label.ljust(_RESULT) + detail, show_elapsed=False
                )
                result.finish_as_success()
                row.set(result)
            elif i == len(task.done):
                row.set(active)
            elif final:
                row.clear()
            else:
                row.set(_Pending(_STEPS[i]))

    def close(self, task: Progress, error: BaseException | None, broken: bool) -> None:
        # Exit auto_refresh before finishing the footer, including after errors.
        with self.stack:
            if broken or self.group is None or (error is None and not task.selected):
                return
            label = (
                task.phase[0]
                if error
                else CHECK_FILES.ljust(_RESULT) + f"{task.current} verified"
            )
            result = self.api.Status(label, show_elapsed=False)
            self._show(task, result, final=True)
            for widget in (result, self.group):
                if isinstance(error, KeyboardInterrupt):
                    widget.finish_as_interrupted()
                elif error is not None:
                    widget.finish_as_failure()
                else:
                    widget.finish_as_success()
            self.keep = True
