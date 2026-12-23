"""The active footer owns terminal writes, including notices from other threads."""

import io
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier, Event, current_thread, get_ident
from unittest.mock import Mock

from venv_recipes._terminal import Live


class TerminalTests(unittest.TestCase):
    def test_idle_task_refreshes_even_when_the_only_worker_is_busy(self) -> None:
        busy, release, animated = Event(), Event(), Event()
        frames = []

        def work() -> None:
            busy.set()
            release.wait(5)

        def render() -> None:
            frames.append(current_thread())
            if len(frames) >= 4:
                animated.set()

        footer = Mock(render=render)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(work)
            try:
                self.assertTrue(busy.wait(3))
                with closing(Live(footer, interval=0.01)) as live:
                    live.start()
                    self.assertTrue(animated.wait(3))
                    self.assertFalse(future.done())
                self.assertFalse(frames[0].is_alive())
                self.assertEqual(len(set(frames)), 1)
            finally:
                release.set()
            future.result()
        footer.finish.assert_called_once()

    def test_parallel_lines_and_frames_use_one_writer_and_drain_before_exit(
        self,
    ) -> None:
        writers: set[int] = set()
        events: list[str] = []

        class Stream(io.StringIO):
            def write(self, text: str, /) -> int:
                writers.add(get_ident())
                events.append("line")
                return super().write(text)

        def record(action: str) -> None:
            writers.add(get_ident())
            events.append(action)

        footer = Mock(render=lambda: record("draw"), finish=lambda: record("finish"))
        streams = (Stream(), Stream())
        ready = Barrier(4, timeout=5)
        with closing(Live(footer, interval=60)) as live:
            live.start()
            live.start()

            def send(worker: int) -> None:
                ready.wait()
                for n in range(50):
                    live.message(f"{worker}/{n}", file=streams[worker % 2])

            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(send, range(4)))
        live.close()
        self.assertEqual(len(writers), 1)
        self.assertNotIn(get_ident(), writers)
        self.assertEqual(events[0], "draw")
        self.assertEqual(events[-1], "finish")
        self.assertEqual(events.count("finish"), 1)
        for i, stream in enumerate(streams):
            lines = stream.getvalue().splitlines()
            self.assertEqual(len(lines), 100)
            for k in (i, i + 2):
                self.assertEqual(
                    [line for line in lines if line.startswith(f"{k}/")],
                    [f"{k}/{n}" for n in range(50)],
                )
        with self.assertRaises(RuntimeError):
            live.message("too late")
        with self.assertRaises(RuntimeError):
            live.start()

    def test_bad_terminal_preserves_notices_and_the_original_exception(self) -> None:
        footer = Mock()
        footer.render.side_effect = OSError("no display")
        footer.finish.side_effect = OSError("already closed")
        broken = io.StringIO()
        broken.close()
        good = io.StringIO()
        with self.assertRaises(KeyboardInterrupt), closing(Live(footer)) as live:
            live.start()
            live.message("unavailable", file=broken)
            live.message("Interrupted", file=good)
            raise KeyboardInterrupt
        self.assertEqual(good.getvalue(), "Interrupted\n")
        footer.clear.assert_called_once()
        footer.finish.assert_called_once()

    def test_invalid_refresh_interval(self) -> None:
        for value in (0, -1, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Live(Mock(), interval=value)
