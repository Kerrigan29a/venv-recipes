# File verification with ansi-footer 0.8.0rc1

24 December 2026 · [Release](https://github.com/Kerrigan29a/py_ansi_footer/releases/tag/v0.8.0rc1) · [Estimator proposal](https://github.com/Kerrigan29a/py_ansi_footer/issues/19)

The [release wheel](https://github.com/Kerrigan29a/py_ansi_footer/releases/download/v0.8.0rc1/ansi_footer-0.8.0rc1-py3-none-any.whl)
matched the published SHA-256
`2634ab74ce40ad974fa5db8063b400f66ff2afaa9853ecd32be5239cc890f6ff`.
All 33 entries matched the wheel inventory. The 29 package files matched
the [tagged source](https://github.com/Kerrigan29a/py_ansi_footer/tree/b3dc07d13a5bfe39e1b03f7f11703c94a44ace54/src/ansi_footer).
Both sources share a GitHub trust boundary. This candidate requires the
GitHub wheel when installing from a fresh environment.

## What changed

The manager now uses native pending markers and starts each active widget
explicitly. The library's `LinearCostEstimator` replaces the fit prototyped
in the [previous demo](ansi-footer-0.7.0rc1.md). The manager samples every
128 files and waits for three seconds and 5% of both totals. Redraws do
not produce samples.

Extraction measures bytes as it writes. File verification counts the bytes
already read by the hashing workers. The manager keeps these totals in
memory and preserves the existing receipt and SDK lock formats. A separate
`check --lock` has the file count alone. The local demo retains the byte
total in its parent process and starts sampling when the child opens the
receipt, excluding interpreter startup.

## Lean 4.37.1 on macOS x86-64

The archive contained 18,687 installed files. The table shows mean absolute
error in seconds from the first numeric ETA to the first successful frame.
The comparison uses the same frames, dividing remaining files by the
displayed rate and rounding up to whole seconds.

| Run | Phase | Frames | Linear cost | Count only |
|---|---|---:|---:|---:|
| Installed manager, Python 3.14 | Check files | 36 | 0.49 | 0.82 |
| Local demo, Python 3.9 | Check files | 43 | 0.35 | 0.71 |
| Local demo, Python 3.9 | Check lock | 47 | 0.42 | 1.47 |

These are individual runs on one machine. Disk load and file order affect
the results. Extraction still has no ETA by default. A first install lacks
a trustworthy uncompressed total, and the previous extraction experiment
showed large errors even with a known size.
