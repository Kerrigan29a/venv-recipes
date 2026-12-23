"""Presentation cannot authorize bytes, hide an error or contaminate stdout."""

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
        self.api.auto_refresh.assert_not_called()

    def test_disabled_and_noninteractive_streams_never_load_the_renderer(self) -> None:
        for settings in (dict(TERM="dumb"), dict(VENV_RECIPES_PROGRESS="off")):
            with patch.dict(os.environ, settings, FORCE_COLOR="1"), Progress() as task:
                task.update("Connecting")
                self.assertIsNone(byte_counter(task, "Download", 10))
        with redirect_stderr(io.StringIO()), Progress() as task:
            task.update("Connecting")
        self.renderer.assert_not_called()
        self.assertEqual(self.err.getvalue(), "")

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
        with patch("time.monotonic", return_value=3), Progress() as quiet:
            short = byte_counter(quiet, "Quick", 100, defer=True)
            assert short
            short(100)
        self.renderer.assert_not_called()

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

    def test_one_refresh_scope_surrounds_all_phases_and_closes_before_footer(
        self,
    ) -> None:
        calls = []
        footer = self.api.Footer.return_value
        refresh = self.api.auto_refresh.return_value
        footer.__exit__.side_effect = lambda *args: calls.append("finish")
        refresh.__exit__.side_effect = lambda *args: calls.append("stop")
        with Progress(name="tool") as task:
            task.update("Resolve release")
            task.install("1.2.3", "upstream")
            task.transfer(0)
            task.update("Download", 0, 100, "bytes")
            task.update("Download", 50, 100, "bytes")
            task.retry(1)
            task.transfer(50)
            task.update("Resume", 50, 100, "bytes")
            task.update("Resume", 100, 100, "bytes")
            task.received(100)
            self.assertEqual(task.done, (("Download", "100 B    Resumed at 50 B"),))
            task.update("Check SHA-256", 100, 100, "bytes")
            task.verified()
            task.update("Extract", 42, unit="files")
            task.extracted()
            task.update("Check files", 42, 42, "files")
            self.assertEqual(task.done[-1], ("Extract", "42 files"))
            self.assertFalse(calls)
        task.close()
        self.api.auto_refresh.assert_called_once_with(footer)
        refresh.__enter__.assert_called_once()
        self.assertEqual(calls, ["stop", "finish"])
        self.api.Group.return_value.finish_as_success.assert_not_called()

    def test_display_failures_do_not_mask_the_original_error(self) -> None:
        for when in ("__enter__", "__exit__"):
            self.api.reset_mock()
            self.api.auto_refresh.return_value.__enter__.side_effect = None
            refresh = self.api.auto_refresh.return_value
            getattr(refresh, when).side_effect = OSError("closed")
            footer = self.api.Footer.return_value
            footer.__exit__.side_effect = OSError("still closed")
            task = Progress()
            with (
                self.subTest(when=when),
                self.assertRaisesRegex(ValueError, "mismatch"),
            ):
                with task:
                    task.update("Downloading")
                    task.update("Checking")
                    raise ValueError("archive mismatch")
            self.assertFalse(task.enabled)
            footer.__exit__.assert_called_once()

    def test_style_choices_do_not_query_stdin(self) -> None:
        for style in ("auto", "dark", "light", "ascii"):
            with (
                patch.dict(os.environ, VENV_RECIPES_PROGRESS=style, NO_COLOR=""),
                Progress() as progress,
            ):
                progress.update("Connecting")
        self.assertEqual(self.api.DarkStyle.call_count, 2)
        self.api.LightStyle.assert_called_once_with()
        self.api.ASCIIStyle.assert_called_once_with()
        self.api.has_dark_background.assert_not_called()
