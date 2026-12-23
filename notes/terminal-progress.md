# A progress display for a verified install

23 December 2026 · [Manager before this experiment](https://github.com/Kerrigan29a/venv-recipes/tree/39c58e2ea407b6f32f33e5777548eb2e4e7b3d0b) · [ansi-footer 0.5.0 design](https://github.com/Kerrigan29a/py_ansi_footer/blob/6f2c35a21ad92098590a3d2cbf73929f9a81e9c5/DESIGN.md)

A user watching the first launch needs to know which release is being installed, what the wait is for and which checks have passed. A user running an installed tool usually needs no display. Keep the two paths separate.

## What the library already does

I ran the three examples in an 80-column pseudo-terminal on macOS, with the default, ASCII, dark and light styles. All twelve runs restored the scrolling region. I used the 0.5.0 wheel and checked the examples against the source revision above.

| Example | Useful behavior | Where it fits |
|---|---|---|
| [Single bar](https://github.com/Kerrigan29a/py_ansi_footer/blob/6f2c35a21ad92098590a3d2cbf73929f9a81e9c5/examples/simple.py) | A known total, a count and a distinct finish operation | A standalone check with an expected file count |
| [Sequential stages](https://github.com/Kerrigan29a/py_ansi_footer/blob/6f2c35a21ad92098590a3d2cbf73929f9a81e9c5/examples/dynamic_pipeline.py) | A manual `Group` owns the outcome. A `Slot` replaces a status with a measurable task | Installation, retry, resume and the transition from download to verification |
| [Parallel downloads](https://github.com/Kerrigan29a/py_ansi_footer/blob/6f2c35a21ad92098590a3d2cbf73929f9a81e9c5/examples/thread_pool.py) | One coordinator owns terminal writes. Independent jobs can use `GroupAll` and a parallel ETA | Hashing has one inventory and one result. Show one aggregate count, even with 32 workers |

A slot forgets a displaced widget. A group's overall success must follow the actual operation. A failed hash comparison, a rejected receipt or a failed selection can still occur after a counter reaches its total.

## Three layouts

I exercised each layout with the same simulated interruption, resume, digest comparison, extraction and file check. The prototype rendered 39 frames at 18 widths from 8 to 160 columns in all four styles. All 8,424 views fit their cell budget. A clipped label can still be hard to understand, so narrow terminals need a shorter layout.

| Layout | Rows | Strength | Cost |
|---|---:|---|---|
| Compact | 2 | Identity, elapsed time and current task stay visible | Previous stages disappear |
| Focus | 3 | Explains retries, transfer speed and the source of a check | Fast verification stages are easy to miss |
| Steps | 5 | A user can distinguish a finished transfer from a verified archive and installed files | Empty stages waste space on a cache hit or a standalone check |

**Decision.** Use Steps for a fresh install and Compact for a single operation. On a short terminal, preserve the current operation before showing any history. Leave at least two rows for ordinary output. Use the rate from Focus when there is space on the transfer row.

```text
gh 2.108.0    macOS x86_64                                              00:00:06
├ ✓ Download       15.2 MiB    Resumed at 7.6 MiB
├ ✓ Check SHA-256  Matches the lock
├ ✓ Extract        2 files
╰ ✓ Check files    2 verified
```

The local replay used the official archive and a simulated connection failure. Changing one byte in memory produced `✗ Check SHA-256` and no extraction or file check. The concise labels distinguish an archive digest comparison from reading the extracted files again. A cryptographic signature would need a separate verification step and a trusted signer.

## Two misleading measurements

- **Units.** The demo archive has 15,944,025 bytes. Breaking at byte 7,972,012 produced `7/16 MiB` and `43%` when the manager rounded down the numerator and rounded up the denominator. The transfer was 49.999997% complete. Calculate the ratio in bytes, format the units at display time and reserve 100% for the exact end.
- **Resume.** At a simulated offset of 500 MiB in a 1,000 MiB archive, the next 20 MiB took two seconds. A new bar initialized with the saved bytes estimated two seconds left. The observed 10 MiB/s implies 48 seconds. The absolute offset belongs in the bar. Only bytes received in the current attempt belong in the rate. Suppress unsupported estimates, including an overall ETA for sequential stages of unknown duration.

## Keeping the terminal responsive

A blocking read can leave a callback-driven display frozen. A dedicated thread in [`Live`](../venv_recipes/_terminal.py) wakes on a monotonic 100 ms schedule or when it receives a line. It skips missed frames. The hashing pool can be busy, even with one worker, without occupying the terminal thread. The interval is a target. A slow terminal or a long native operation holding the GIL can delay a frame.

[`Progress`](../venv_recipes/_progress.py) updates the current widget under the same lock used to read the tree. Each counter holds its latest value. Even the last update before a pause must reach that widget. Only complete messages use a queue. The writer prints them between frames in arrival order, including when standard output and standard error share a terminal.

A parent task can lend a slot and its writer to an inner operation. Only the owner drains the queue, finishes the footer and joins the writer. Join outside the widget lock. The CLI then emits its result or starts the native command. While a footer is live, use `live.message(text)` for notices. Direct `print` calls and subprocesses inheriting the terminal bypass this coordination. Capture their output or wait for the footer to finish. Leave the global Python streams alone.

In a local replay the one-second retry produced ten frames and one connection-loss notice. [Concurrency tests](../tests/test_terminal.py) cover an occupied pool, simultaneous producers on both streams, a broken display and shutdown. Tests use events to check progress independently of machine speed.

## Boundaries

Keep the display on interactive standard error. Preserve program output, JSON, exit codes and a quiet fast path. Let the library handle terminal geometry and cleanup. Avoid the examples' automatic background probe in a launcher because [the probe reads standard input](https://github.com/Kerrigan29a/py_ansi_footer/blob/6f2c35a21ad92098590a3d2cbf73929f9a81e9c5/README.md#detecting-the-terminal-background) before the program runs. Keep the terminal title unchanged.

Use only validated identities and local descriptions. Do not copy signed URLs, arbitrary archive member names, environment values or exception text into a widget. Report a match to a lock only when a lock was supplied. A digest from an upstream release and a digest pinned independently offer different guarantees.
