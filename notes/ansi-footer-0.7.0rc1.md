# Evaluating ansi-footer 0.7.0rc1

24 December 2026 · [Release](https://github.com/Kerrigan29a/py_ansi_footer/releases/tag/v0.7.0rc1) · [Manager baseline](https://github.com/Kerrigan29a/venv-recipes/tree/7ba0a5df7c1399834941a246c2da0c596bbef9a4) · [ETA request](https://github.com/Kerrigan29a/py_ansi_footer/issues/18)

## Recommendation

Adopt the new task lifecycle when a stable wheel is available. The release
candidate is distributed on GitHub only. The project still pins 0.6.0.
Changing only the installed library failed four of seven terminal tests.
Active rows stayed pending and lost their animation, speed and ETA.

In the isolated build, replacing `_Pending` with a native `Status` and
calling `start()` on each active widget and group fixed all seven tests.
Starting a group leaves its children pending. The native dot takes the
muted color and its label retains the normal text color. A status started
at the beginning of a phase can keep time while its slot shows a progress
bar. Update the status text and finish it to display the measured duration.
The retry countdown remains application code. The bouncing track comes
from the tagged example and is separate from the wheel's public API.
At 27 and 28 columns the ASCII `Clean up` label remained in the same
column as the track appeared, resolving the [resize case](https://github.com/Kerrigan29a/py_ansi_footer/issues/17).

## What the library measures

The application can supply a duration independently of the visible unit.

```python
from ansi_footer import Progress

bar = Progress(label="Extract", total=100, unit="files").start()
bar.update(5, eta_seconds=None)
bar.update(25, eta_seconds=42)
assert bar.eta_seconds() == 42
bar.advance(1)  # Resume the built-in estimate.
```

The supplied value stays fixed between updates. Refreshes never add
measurements. The value also reaches parallel groups when the row hides
its own ETA. A running task at the target reports zero and still requires
an explicit outcome. An application can supply a duration with an unknown
file count if it has another measure of remaining work.

## Preview measurements

The Lean 4.37.1 macOS x86_64 archive expands to 18,687 installed files.
The demo used 3,497,188,916 bytes measured on an earlier verified run of
that exact archive, keyed by its SHA-256. The receipt contains a file
count. The compressed stream does not declare the installed size. A first
installation without reliable totals should leave the extraction ETA
unknown. Both checks can reuse the byte count observed during extraction.
The estimate never participates in the integrity checks.

The preview fits a nonnegative fixed cost per 128 files and a cost per MiB.
It retains running sums and waits for three seconds, three complete blocks
and at least 5% of both totals. An early prototype sampled the independent
check by time, skipped block boundaries and fell back to bytes alone. It
predicted 348 seconds with about 18 seconds left. The final preview sends
one sample per complete block plus the final count and excludes process
startup from the fit.

The table gives mean absolute error in seconds for two terminal runs
on the same Mac. Each pair compares the custom ETA with a count-only ETA
reconstructed from the displayed files per second. Both estimates use the
same frames after the first numeric prediction. Times are rounded up to
whole seconds and measured against the first frame reporting success.

| Phase | Python 3.9 custom | 3.9 count only | Python 3.14 custom | 3.14 count only |
|---|---:|---:|---:|---:|
| Extract | 11.44 | 5.04 | 5.66 | 3.52 |
| Check files | 0.79 | 2.60 | 0.63 | 2.25 |
| Check lock | 2.87 | 9.64 | 0.51 | 2.51 |

These are individual runs under varying disk load. They do not measure
the effect of Python versions. The preview enables the custom estimate
for both checks. Extraction keeps the counter and rate by default. The
optional `--lean --extract-eta` mode reproduces the experiment with the
previous size measurement. A further Python 3.9 run with the default
settings recorded 0.52 seconds of mean absolute error for `Check files`
and 0.95 seconds for `Check lock`. The latter runs in a separate process.
The demo passes it the lock and receives file and byte counts. These
measurements leave the existing trusted receipt format unchanged.

## Evidence

The local wheel matched the release asset SHA-256
`cee1b9e4765f31dd784c4bb08f308d3c77418d3ff591789db3cfb2de91842816`.
All 31 files were accounted for in `RECORD`. All 27 package files matched
the [tagged source](https://github.com/Kerrigan29a/py_ansi_footer/tree/a4f2e3334ecad00ab928ac94407edb1c455f0183/src/ansi_footer).

The isolated source copy updated the dependency, its test fixtures and
the four local wheel hashes together. All 166 tests passed on Python 3.14.
The macOS terminal tests covered Python 3.9 and 3.14, including the native
manager display and a separate demo panel. The gh replay resumed at byte
7,972,012 and a modified archive failed SHA-256 verification. Interrupting
Lean extraction moved the spinner to cleanup and removed the temporary
environment. The [library workflow](https://github.com/Kerrigan29a/py_ansi_footer/actions/runs/51463069749)
also tested Linux and Windows. The manager integration ran locally on macOS.
