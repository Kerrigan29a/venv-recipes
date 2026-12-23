"""Interactive status must never affect validation or contaminate stdout."""

import io
import os
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from unittest.mock import Mock, call, patch

from venv_recipes._progress import Progress, _Bytes, byte_counter
from venv_recipes._sdk_tree import MIB
from venv_recipes._terminal import Live


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


class ProgressTests(unittest.TestCase):
    def setUp(self) -> None:
        self.err = self.enterContext(redirect_stderr(Terminal()))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, TERM="xterm"))
        os.environ.pop("VENV_RECIPES_PROGRESS", None)
        self.renderer = self.enterContext(patch("venv_recipes._progress.import_module"))
        self.api = self.renderer.return_value

    def tearDown(self) -> None:
        self.assertEqual(self.out.getvalue(), "")

    def test_missing_renderer_and_unsupported_terminal_use_plain_text(self) -> None:
        for missing in (True, False):
            with self.subTest(missing=missing):
                self.renderer.side_effect = ImportError if missing else None
                self.api.Footer.return_value.supports_live_rendering = False
                with closing(Progress()) as progress:
                    progress.update("Checking", 2, 2, "files")
                self.assertIn("Checking  2/2 files", self.err.getvalue())
                self.assertNotIn("\x1b", self.err.getvalue())
                self.err.seek(0)
                self.err.truncate()

    def test_disabled_and_noninteractive_streams_never_load_the_renderer(self) -> None:
        for settings in (dict(TERM="dumb"), dict(VENV_RECIPES_PROGRESS="off")):
            with patch.dict(os.environ, settings), closing(Progress()) as progress:
                progress.update("Connecting")
                self.assertIsNone(byte_counter(progress, "Download", 10))
        with redirect_stderr(io.StringIO()), closing(Progress()) as progress:
            progress.update("Connecting")
        self.renderer.assert_not_called()
        self.assertEqual(self.err.getvalue(), "")

    def test_widgets_switch_on_phase_or_known_size_and_finish_once(self) -> None:
        footer = self.api.Footer.return_value
        slot = footer.add.return_value
        with closing(Progress()) as progress:
            progress.update("Download", 10, 0, "bytes")
            progress.update("Download", 10, 25, "bytes")
            progress.update("Download", 25, 25, "bytes")
            progress.update("Extracting", 1, unit="files")
            progress.update("Checking", 0, 8, "files")
        self.assertEqual(
            self.api.Progress.call_args_list,
            [
                call(
                    label="Checking",
                    total=8,
                    current=0,
                    unit="files",
                    show_elapsed=False,
                    show_eta=False,
                    show_percent=True,
                )
            ],
        )
        self.assertEqual(self.api.Status.call_count, 2)
        self.assertEqual(
            slot.set.call_args_list[1:3],
            [call(_Bytes("Download", 10, 25)), call(_Bytes("Download", 25, 25))],
        )
        footer.render.assert_called()
        footer.finish.assert_called_once()

    def test_nested_steps_share_the_outer_writer_until_the_task_finishes(self) -> None:
        footer = Mock()
        slot = Mock()
        with closing(Live(footer)) as live:
            live.start()
            with Progress(name="tool") as progress:
                progress.attach(self.api, live, slot)
                progress.install("1.2.3", "upstream")
                progress.update("Check files", 2, 2, "files")
                progress.selected = True
            self.renderer.assert_not_called()
            self.api.Group.return_value.finish_as_success.assert_called_once()
            slot.set.assert_called()
            footer.finish.assert_not_called()
            live.message("A later phase is still running.")
        self.assertEqual(self.err.getvalue(), "A later phase is still running.\n")
        footer.finish.assert_called_once()

    def test_last_sample_before_a_stall_survives_without_another_update(self) -> None:
        with patch("time.monotonic", return_value=2.0), Progress() as progress:
            progress.update("Download", 0, 1000, "bytes")
            slot = self.api.Footer.return_value.add.return_value
            bar = slot.set.call_args.args[0]
            for n in range(1, 900):
                progress.update("Download", n, 1000, "bytes")
            self.assertEqual(bar.current, 899)
            slot.set.assert_called_once()
            progress.update("Extract", 0, unit="files")
            progress.update("Extract", 23, unit="files")
            self.api.Status.return_value.update.assert_called_with("Extract  23 files")
            progress.update("Check files", 0, 23, "files")
            progress.update("Check files", 21, 23, "files")
            self.api.Progress.return_value.update.assert_called_with(21)

    def test_display_failure_cannot_mask_the_original_error(self) -> None:
        footer = self.api.Footer.return_value
        footer.render.side_effect = OSError("closed")
        footer.finish.side_effect = OSError("still closed")
        with (
            self.assertRaisesRegex(ValueError, "mismatch"),
            closing(Progress()) as progress,
        ):
            progress.update("Downloading")
            progress.update("Checking")
            raise ValueError("archive mismatch")
        footer.render.assert_called_once()
        footer.finish.assert_called_once()

    def test_rounded_units_do_not_complete_early_and_fast_checks_stay_quiet(
        self,
    ) -> None:
        progress = Mock(spec=Progress)
        progress.enabled = True
        report = byte_counter(progress, "Reading", MIB + 1)
        assert report
        report(MIB)
        report(MIB + 1)
        self.assertEqual(
            progress.update.call_args_list,
            [
                call("Reading", 0, MIB + 1, "bytes"),
                call("Reading", MIB, MIB + 1, "bytes"),
                call("Reading", MIB + 1, MIB + 1, "bytes"),
            ],
        )
        with patch("time.monotonic", return_value=3), closing(Progress()) as quiet:
            short = byte_counter(quiet, "Quick", 100, defer=True)
            assert short
            short(100)
        self.renderer.assert_not_called()

    def test_fraction_uses_original_bytes_even_at_the_final_byte(self) -> None:
        style = Mock()
        style.status.running = (Mock(),)
        style.status.running[0].render.return_value = "+"
        for cell, glyph in (("filled", "#"), ("empty", "."), ("head", ">")):
            getattr(style.progress, cell).repeat.side_effect = glyph.__mul__
        for current, total, percent in (
            (7_972_012, 15_944_025, "50%"),
            (MIB, MIB + 1, "99%"),
            (11, 11, "100%"),
        ):
            bar = _Bytes("Resume", current, total, "4.3 MiB/s")
            for width in (12, 24, 32, 40, 48, 60, 80, 120):
                (row,) = bar.view(width, style)
                self.assertIn(percent, row)
                self.assertLessEqual(len(row), width)
                if width >= 80:
                    self.assertIn("4.3 MiB/s", row)

    def test_previous_bytes_do_not_inflate_the_rate_or_survive_restart(self) -> None:
        with Progress() as progress:
            progress.install("1.2.3", "the lock")
            with patch("time.monotonic", return_value=10):
                progress.transfer(500 * MIB)
            with patch("time.monotonic", return_value=12):
                progress.update("Resume", 520 * MIB, 1000 * MIB, "bytes")
            slot = self.api.Footer.return_value.add.return_value
            self.assertEqual(slot.set.call_args.args[0].detail, "10.0 MiB/s")
            progress.received(1000 * MIB)
            self.assertIn("Resumed at 500.0 MiB", progress.done[0][1])
            self.assertEqual(len(progress.done), 1)
            progress.retry(0)
            self.assertFalse(progress.done)
            progress.transfer(0)
            progress.received(1000 * MIB)
            self.assertNotIn("Resumed", progress.done[0][1])

    def test_installation_only_succeeds_after_selection(self) -> None:
        with Progress(name="tool") as progress:
            progress.install("1.2.3", "the lock")
            progress.transfer(0)
            progress.received(3)
            progress.update("Check SHA-256", 3, 3, "bytes")
            self.assertEqual(len(progress.done), 1)
            progress.verified()
            progress.update("Extract", 42, unit="files")
            progress.extracted()
            self.assertEqual(
                progress.done,
                (
                    ("Download", "3 B"),
                    ("Check SHA-256", "Matches the lock"),
                    ("Extract", "42 files"),
                ),
            )
            progress.update("Check files", 42, 42, "files")
        group = self.api.Group.return_value
        group.finish_as_success.assert_not_called()
        with Progress(name="tool") as progress:
            progress.install("1.2.3", "the lock")
            progress.update("Check files", 42, 42, "files")
            progress.selected = True
        group.finish_as_success.assert_called_once()

    def test_only_an_install_with_room_keeps_all_four_steps(self) -> None:
        with (
            patch.dict(os.environ, COLUMNS="80", LINES="20"),
            Progress(name="tool", host="Linux x86_64") as progress,
        ):
            progress.install("1.2.3", "upstream")
            progress.update("Download", 0, 100, "bytes")
            self.api.Group.return_value.update.assert_called_with(
                "tool 1.2.3    Linux x86_64"
            )
            self.assertEqual(
                [c.args[0].strip() for c in self.api.Text.call_args_list],
                ["Check SHA-256", "Extract", "Check files"],
            )
            self.api.Text.reset_mock()
            with patch.dict(os.environ, LINES="6"):
                progress.update("Resume", 50, 100, "bytes")
            with patch.dict(os.environ, COLUMNS="35"):
                progress.update("Check SHA-256", 100, 100, "bytes")
            self.api.Text.assert_not_called()
            progress.update("Extract", 3, unit="files")
            self.api.Text.assert_called()
        self.api.Text.reset_mock()
        with Progress(name="tool") as check:
            check.update("Check files", 4, 17, "files")
        self.api.Text.assert_not_called()

    def test_local_and_cached_archives_do_not_claim_a_download(self) -> None:
        for local, label in ((True, "Read archive"), (False, "Read cache")):
            with self.subTest(local=local), Progress(name="tool") as progress:
                progress.install("1.2.3", "the supplied hash")
                progress.update(label, 15, 15, "bytes")
                if local:
                    progress.received(15, local=True)
                progress.verified()
                self.assertEqual(
                    progress.done,
                    ((label, "15 B"), ("Check SHA-256", "Matches the supplied hash")),
                )

    def test_digest_failure_and_interrupt_are_distinct(self) -> None:
        for error in (ValueError("digest mismatch"), KeyboardInterrupt()):
            with self.subTest(error=error):
                self.api.reset_mock()
                with self.assertRaises(type(error)), Progress(name="tool") as progress:
                    progress.install("1.2.3", "upstream")
                    progress.update("Check SHA-256", 3, 3, "bytes")
                    raise error
                result = self.api.Status.return_value
                result.finish_as_success.assert_not_called()
                if isinstance(error, KeyboardInterrupt):
                    result.finish_as_interrupted.assert_called_once()
                    self.api.Group.return_value.finish_as_interrupted.assert_called_once()
                else:
                    result.finish_as_failure.assert_called_once()
                    self.api.Group.return_value.finish_as_failure.assert_called_once()
                self.api.Footer.return_value.finish.assert_called_once()

    def test_style_choices_do_not_query_stdin(self) -> None:
        for style in ("dark", "light", "ascii"):
            with (
                patch.dict(os.environ, VENV_RECIPES_PROGRESS=style, NO_COLOR=""),
                Progress() as progress,
            ):
                progress.update("Connecting")
        for choice in (self.api.DarkStyle, self.api.LightStyle, self.api.ASCIIStyle):
            choice.assert_called_once_with()
        self.api.has_dark_background.assert_not_called()
