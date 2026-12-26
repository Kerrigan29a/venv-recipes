"""Exercise the manager with the actual renderer installed from the development lock."""

import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from threading import Event
from unittest.mock import patch

import ansi_footer as af
from ansi_footer.segment import cell_width

from venv_recipes._progress import Progress
from venv_recipes._sdk_tree import MIB


class Terminal(io.StringIO):
    """Provide an isolated TTY with no process-wide descriptor redirection."""

    def isatty(self) -> bool:
        return True


class TerminalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.err = self.enterContext(redirect_stderr(Terminal()))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(
            patch.dict(
                os.environ,
                TERM="xterm",
                COLUMNS="100",
                LINES="24",
                NO_COLOR="",
                VENV_RECIPES_PROGRESS="auto",
            )
        )

    def tearDown(self) -> None:
        self.assertEqual(self.out.getvalue(), "")

    def test_idle_task_refreshes_and_releases_terminal_before_launch(self) -> None:
        next_frame = Event()

        class Recording(Terminal):
            def write(self, text: str, /) -> int:
                if "⠙" in text:
                    next_frame.set()
                return super().write(text)

        with redirect_stderr(Recording()), Progress() as task:
            task.update("Connecting")
            self.assertTrue(next_frame.wait(4))
        assert task.display is not None
        self.assertIsNone(task.display.layout(80, None))

    def test_late_total_and_resumed_bytes_keep_the_same_rate_sample(self) -> None:
        with Progress(name="tool") as task:
            task.install("2.0", "the lock")
            task.transfer(500 * MIB)
            task.update("Resume", 500 * MIB, 0, "bytes")
            assert task.display is not None
            meter = task.display.active
            self.assertIsInstance(meter, af.Progress)
            self.assertIsNone(meter.total)
            task.update("Resume", 520 * MIB, 1024 * MIB, "bytes")
            self.assertIs(task.display.active, meter)
            self.assertEqual(meter.total, 1024 * MIB)
            (row,) = meter.view(110, af.DEFAULT_STYLE)
            self.assertIn("GiB", row)
            self.assertIn("ETA", row)
            self.assertIn("50%", row)
            task.retry(1)
            paused = task.display.active
            (row,) = paused.view(110, af.DEFAULT_STYLE)
            self.assertIn("Retry", row)
            self.assertIn("50%", row)
            self.assertNotIn("/s", row)
            task.transfer(0)
            task.update("Download", 0, 1024 * MIB, "bytes")
            self.assertIsNot(task.display.active, meter)
            task.received(1024 * MIB)
            self.assertEqual(task.done, (("Download", "1.0 GiB"),))

    def test_replacing_a_known_total_starts_a_new_meter(self) -> None:
        with Progress() as task:
            task.update("Download", 3, 10, "bytes")
            assert task.display is not None
            previous = task.display.active
            task.update("Download", 0, 20, "bytes")
            self.assertIsNot(task.display.active, previous)
            self.assertEqual(task.display.active.total, 20)
            self.assertEqual(task.display.active.current, 0)

    def test_consecutive_connection_failures_keep_the_confirmed_offset(self) -> None:
        with Progress(name="tool") as task:
            task.install("2.0", "the lock")
            task.transfer(0)
            task.update("Download", 5 * MIB, 10 * MIB, "bytes")
            assert task.display is not None
            for delay in (1, 2, 4):
                # The next attempt can fail before the server sends any headers.
                task.retry(delay)
                (line,) = task.display.active.view(100, af.DEFAULT_STYLE)
                self.assertIn("5.0/10.0 MiB", line)
                self.assertIn("50%", line)
                self.assertNotIn("/s", line)
            task.retry(0)
            task.retry(1)
            (line,) = task.display.active.view(100, af.DEFAULT_STYLE)
            self.assertIn("0 B", line)
            self.assertNotIn("50%", line)

    def test_each_sample_reaches_the_meter_and_no_count_implies_success(self) -> None:
        with Progress(name="tool") as task:
            task.install("2.0", "the lock")
            task.transfer(0)
            task.update("Download", 0, 1000, "bytes")
            assert task.display is not None
            meter = task.display.active
            for n in range(1, 1000):
                task.update("Download", n, 1000, "bytes")
            self.assertIs(task.display.active, meter)
            self.assertEqual(meter.current, 999)
            self.assertIn("99%", meter.view(32, af.ASCIIStyle())[0])
            task.update("Download", 1000, 1000, "bytes")
            self.assertEqual(meter.state, af.StatusState.RUNNING)
            self.assertFalse(task.done)
        self.assertIsNone(task.display.layout(80, None))

    def test_resize_preserves_active_progress_and_only_the_dot_is_muted(self) -> None:
        with Progress(name="tool", host="Linux x86_64") as task:
            task.install("1.2.3", "upstream")
            task.update("Download", 5, 10, "bytes")
            display = task.display
            assert display is not None
            self.assertIsNone(display.layout(100, 0))
            self.assertIs(display.layout(60, 1), display.active)
            self.assertIs(display.layout(32, 8), display.active)
            self.assertIs(display.layout(100, 5), display.group)
            for style in (
                af.DarkStyle(),
                af.LightStyle(),
                af.ASCIIStyle(),
                af.DEFAULT_STYLE,
            ):
                symbol = "o" if isinstance(style, af.ASCIIStyle) else "•"
                marker = replace(style.tree.branch, text=symbol).render()
                rows = display.group.view(100, style, animation_step=0)
                self.assertEqual(len(rows), 5)
                for label, row in zip(
                    ("Check SHA-256", "Extract", "Check files"), rows[2:], strict=True
                ):
                    self.assertTrue(row.endswith(marker + " " + label), repr(row))
                for width in (1, 24, 35, 44, 80, 120):
                    for row in display.layout(width, 5).view(width, style):
                        self.assertLessEqual(cell_width(row), width)
            task.received(10)
            task.update("Check SHA-256", 10, 10, "bytes")
            self.assertNotIn("ETA", display.active.view(100, af.DEFAULT_STYLE)[0])
            task.verified()
            task.update("Extract", 3, unit="files")
            self.assertIsNone(display.active.total)
            task.extracted()
            task.update("Check files", 3, 3, "files")
            row = display.active.view(100, af.DEFAULT_STYLE)[0]
            self.assertIn("files/s", row)
            self.assertNotIn("ETA", row)
            task.selected = True
        summary = display.layout(100, None).view(100, af.DEFAULT_STYLE)
        positions = [
            row.index(detail)
            for row, detail in zip(
                summary,
                ("Linux x86_64", "10 B", "Matches upstream", "3 files", "3 verified"),
                strict=True,
            )
        ]
        self.assertEqual(len(set(positions)), 1)
        self.assertEqual(display.group.state, af.StatusState.SUCCESS)

    def test_file_eta_uses_measured_bytes_and_completed_batches(self) -> None:
        with patch("venv_recipes._terminal.time") as clock, Progress() as task:
            clock.monotonic.return_value = 0.0
            task.update("Extract", 512, unit="files", file_bytes=10 * MIB)
            task.extracted()
            task.update("Check files", 0, 512, "files")
            assert task.display is not None
            meter = task.display.active
            self.assertEqual(meter.state, af.StatusState.RUNNING)

            # Each batch costs one second plus half a second per MiB.
            def sample(files: int, mib: int, seconds: float) -> None:
                clock.monotonic.return_value = seconds
                task.update("Check files", files, 512, "files", file_bytes=mib * MIB)

            sample(128, 1, 1.5)
            sample(256, 5, 4.5)
            self.assertIsNone(meter.eta_seconds())
            sample(384, 7, 6.5)
            self.assertEqual(meter.eta_seconds(), 2.5)
            self.assertIn("ETA 00:00:03", meter.view(110, af.DEFAULT_STYLE)[0])
            sample(385, 8, 7.0)
            self.assertEqual(meter.eta_seconds(), 2.5)
            sample(512, 10, 9.0)
            self.assertEqual(meter.eta_seconds(), 0)
            self.assertFalse(task.selected)

    def test_file_eta_waits_for_evidence_and_drops_an_invalid_size(self) -> None:
        with patch("venv_recipes._terminal.time") as clock, Progress() as task:
            clock.monotonic.return_value = 0.0
            task.update("Extract", 1024, unit="files", file_bytes=100 * MIB)
            task.extracted()
            task.update("Check files", 0, 1024, "files")
            assert task.display is not None
            meter = task.display.active
            for index, mib in enumerate((1, 3, 4), start=1):
                clock.monotonic.return_value = float(index)
                task.update(
                    "Check files", 128 * index, 1024, "files", file_bytes=mib * MIB
                )
            # Three batches have completed, but only 4% of the bytes.
            self.assertIsNone(meter.eta_seconds())
            clock.monotonic.return_value = 4.0
            task.update("Check files", 512, 1024, "files", file_bytes=10 * MIB)
            self.assertIsNotNone(meter.eta_seconds())
            task.update("Check files", 640, 1024, "files", file_bytes=101 * MIB)
            self.assertIsNone(meter.eta_seconds())
            self.assertTrue(task.enabled)
            self.assertEqual(meter.current, 640)

    def test_standalone_check_does_not_guess_a_byte_total(self) -> None:
        with Progress() as task:
            task.update("Check files", 0, 1024, "files")
            task.update("Check files", 600, 1024, "files", file_bytes=4 * MIB)
            assert task.display is not None
            (line,) = task.display.active.view(110, af.DEFAULT_STYLE)
            self.assertIn("600/1024 files", line)
            self.assertNotIn("ETA", line)

    def test_unexpected_files_and_interrupts_never_report_success(self) -> None:
        for error, state in (
            (ValueError("extra file"), af.StatusState.FAILURE),
            (KeyboardInterrupt(), af.StatusState.INTERRUPTED),
        ):
            task = Progress(name="tool")
            with (
                self.subTest(state=state),
                self.assertRaises(type(error)),
                task,
            ):
                task.install("1.2.3", "the lock")
                task.update("Check files", 2, 2, "files")
                task.update("Check files", 3, 2, "files")
                display = task.display
                assert display is not None
                self.assertIsNone(display.active.total)
                self.assertEqual(display.active.current, 3)
                raise error
            assert task.display is not None
            self.assertEqual(task.display.group.state, state)
            self.assertNotIn("verified", self.err.getvalue())

    def test_no_color_does_not_disable_unicode_or_get_overridden_by_force_color(
        self,
    ) -> None:
        with (
            patch.dict(os.environ, NO_COLOR="1", FORCE_COLOR="1"),
            Progress(name="tool") as task,
        ):
            task.install("1.2.3", "the lock")
            task.update("Download", 0, 12, "bytes")
        text = self.err.getvalue()
        self.assertIn("• Check SHA-256", text)
        self.assertNotIn("\x1b[38;", text)
