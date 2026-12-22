"""Interactive status must never affect validation or contaminate stdout."""

import io
import os
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from unittest.mock import Mock, call, patch

from venv_recipes._progress import Progress, byte_counter
from venv_recipes._sdk_tree import MIB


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
                call(label="Download", total=25, unit="bytes", show_percent=True),
                call(label="Checking", total=8, unit="files", show_percent=True),
            ],
        )
        self.assertEqual(self.api.Status.call_count, 2)
        self.assertEqual(slot.set.call_count, 4)
        self.assertEqual(footer.render.call_count, 5)
        footer.finish.assert_called_once()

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
                call("Reading", 0, 2, "MiB"),
                call("Reading", 1, 2, "MiB"),
                call("Reading", 2, 2, "MiB"),
            ],
        )
        with patch("time.monotonic", return_value=3), closing(Progress()) as quiet:
            short = byte_counter(quiet, "Quick", 100, defer=True)
            assert short
            short(100)
        self.renderer.assert_not_called()
