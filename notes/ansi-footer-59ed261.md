# Evaluating ansi-footer 59ed261 and dbdd1ec

23 December 2026 · [Library commit](https://github.com/Kerrigan29a/py_ansi_footer/commit/59ed2610ed73a9e0f30c2f35d3987bd248845a82) · [Manager source](https://github.com/Kerrigan29a/venv-recipes/tree/c9b6c0ec7e70d83e6e628187921530aac397583d) · [Earlier evaluation](ansi-footer-0.5.0.md)

## Decision

Use the native progress widgets and adaptive layout in the next manager revision once these APIs ship under a distinct release number. Keep the current dependency files unchanged during evaluation. The existing managers run with the candidate, but changing a dependency alone leaves their own byte renderer and refresh thread in charge.

## Three wheels share one filename

All three files are named `ansi_footer-0.5.0-py3-none-any.whl`. A version check cannot tell them apart.

| Source | Wheel SHA-256 |
|---|---|
| Current recipe pins | `82fb717142bc4ad11d7f0569b2e4f1ef34bd87f0658140f7b68d1b9188d09c42` |
| [Public release](https://pypi.org/project/ansi-footer/0.5.0/#files) | `90e0061410ffca0bec88a46caebc73b954847f1b832befd642f25151751d5e39` |
| [Actions artifact 17697504920](https://github.com/Kerrigan29a/py_ansi_footer/actions/runs/51420435796/artifacts/17697504920) | `c2395da20289871f0cb5382b11cca7b9423e545d9945557f4de98ac47828263f` |

The ZIP matched the Actions digest `ecb0fa83835ba0490469caa406fd57472f4a8b5bf42840f9e30b075c20b5cdd2`. Its wheel matched the supplied file byte for byte. All 31 archive entries were accounted for in `RECORD`, with matching sizes and hashes for every entry except the self-referential record. The packaged library files and the bouncing example matched the commit. The adapted demo was supplied separately.

In empty environments, `uv pip install --no-index --require-hashes` rejected the candidate under the recipe and public hashes. It also rejected the public and recipe wheels under the candidate hash. Only the candidate provides all the APIs below. Pinning multiple 0.5.0 hashes would allow incompatible code.

## What changed in the interface

| Feature | Observation and recommendation |
|---|---|
| [Narrow meters](https://github.com/Kerrigan29a/py_ansi_footer/issues/10) | The percentage stayed visible from 24 to 37 columns and back, including a two-cell prefix with two extra columns. Remove the custom compact bar. |
| [Clocks](https://github.com/Kerrigan29a/py_ansi_footer/issues/11) | Sum durations before calling `format_elapsed`. Use `format_eta` while a retry deadline is positive. Elapsed time rounds down and remaining time rounds up. |
| [Bytes](https://github.com/Kerrigan29a/py_ansi_footer/issues/12) | Keep raw counts and use `scale_bytes=True` with an empty unit. A 500 MiB offset plus 20 MiB in two seconds gave 10.0 MiB/s and 48 seconds remaining out of 1,000 MiB. One byte before completion still showed 99%. |
| [Resizing](https://github.com/Kerrigan29a/py_ansi_footer/issues/13) | One `Footer(layout=...)` owns the current frame. The demo shows the tree with 10 live rows, a collapsed tree with 6–9, just the active task with 1–5 and nothing with zero. A final budget of `None` restores the full summary. |
| [Blocking steps](https://github.com/Kerrigan29a/py_ansi_footer/issues/14) | The supplied `Bouncing` example worked for manager setup and cleanup. It is an example, separate from the wheel's public API. |
| [Command changes](https://github.com/Kerrigan29a/py_ansi_footer/issues/15) | `update(count, label=...)` preserved the meter and its timer. The counter survived at 21 columns. The full short label `Run offline · lake` and `1/2` fit at 28 columns. The longer label with `--version` needed 39. |

### When an ETA helps

The first Lean extraction showed 25 minutes 56 seconds remaining after 12 files. Extraction took 71 seconds. The counter was accurate, but different files took very different amounts of time. The comparison preview keeps ETA on byte transfers and uses count, percentage and files per second for extraction and verification. At 60 columns the measured rate fits where the estimate previously appeared.

The demo gets its extraction total from a previously verified receipt for that exact archive. Without a trusted count, start with `total=None` and show a count and rate. Call `set_total()` only if a trustworthy total becomes available. The manager must still check the hash and inventory before marking success.

### Transfer rates in 59ed261

The byte display in 59ed261 used the total's unit for speed. With a synthetic 1 GiB download, rates of 1, 10, 50 and 100 MiB/s all displayed as `<0.1 GiB/s`. At one byte below the threshold each rate was distinct. The internal rate and ETA stayed correct. The 667.8 MiB Lean archive stays below this boundary. The [follow-up](#transfer-rates-in-dbdd1ec) verifies the fix for [issue 16](https://github.com/Kerrigan29a/py_ansi_footer/issues/16).

## Test evidence for 59ed261

These are local macOS Intel tests with real archives and temporary environments. The demos replayed local bytes. They did not measure network throughput.

- All four 0.3.0 manager wheels reproduced their pinned hashes. Each installed with the candidate in isolated environments on Python 3.9, 3.12 and 3.14. Dependency checks and `list --installed` passed. Go and rclone coverage ended at the manager entry points.
- GitHub CLI 2.108.0 resumed at byte 7,972,012 of 15,944,025, verified the archive and inventory, checked the lock in a second process and launched twice offline. Changing one byte prevented extraction. Ctrl+C returned 130. Both paths cleaned up.
- Lean 4.37.1 on Python 3.14 took about 124 seconds end to end in the supplied demo. It verified 18,687 files twice, ran `lean` and `lake` offline and removed the temporary environment. A comparison run with the shorter label and file ETA disabled also completed on Python 3.9 with `backports.zstd`.
- Direct installs with the existing `venv-gh` and `venv-lean4` commands passed independent lock checks. The gh lock on stdout was byte-identical to the input JSON while the progress display used stderr.
- For each of Python 3.9 and 3.14, 57,600 synthetic views covered both tools, 15 states, four styles, 60 widths and eight height budgets. The final platform and results shared the same column at 105 cells.
- A shared pseudo-terminal carried 200 alternating stdout and stderr messages plus a UTF-8 character split across two writes. Each arrived intact on 3.9 and 3.14. The refresh and relay threads stopped. Redirected output contained no terminal escapes.
- The project suite passed all 170 tests on each of Python 3.12 and 3.14. Selected upstream runtime suites ran 477 tests on each of 3.9, 3.12 and 3.14, with one platform skip per run.

The [library workflow](https://github.com/Kerrigan29a/py_ansi_footer/actions/runs/51420435796) passed on Linux, Windows and macOS. Run the integrated managers on native runners before release. In particular, check Windows console writes, pipes, interrupted cleanup and the handoff to the launched tool. Keep interactive rendering separate from machine-readable output. A display failure must never repeat an installation or hide a verification error.

## Local comparison

The ignored `dist/footer-preview-59ed261/` directory on the test Mac contains the verified ZIP, its wheel and the comparison demo. The demo checks the requirement file for each tool before loading the display. It uses the existing gh fixtures in `dist/demo/` and links to the Lean archive in `dist/footer-preview/lean/`. Both runs are offline by default. These local fixtures are absent from a fresh clone.

```sh
python3 dist/footer-preview-59ed261/run.py
python3 dist/footer-preview-59ed261/run.py --lean
```

## Transfer rates in dbdd1ec

The [source ZIP](https://github.com/Kerrigan29a/py_ansi_footer/archive/dbdd1ecd0c257b594415d1487823fa91edb06c03.zip) contained 88 files matching the Git tree. Hatchling 1.33.0 built identical wheels directly from that tree and via the source distribution. Both matched the [CI wheel](https://github.com/Kerrigan29a/py_ansi_footer/actions/runs/51435725687/artifacts/17707045355) byte for byte. It still reports version 0.5.0.

| File | SHA-256 |
|---|---|
| Downloaded source ZIP | `f41e0be7ac5858c52eb23c1eff00c06be67fd2f56a707e71d594e4a767678df7` |
| Rebuilt wheel | `087beb8bc74044c7a4997612b6d007e83c48ba8a07cc3050d026878065992785` |

The same preview panel now shows distinct rates for all four speeds. For 20 MiB received in two seconds out of 1 GiB, the rate is `10.0 MiB/s`, progress is `1%` and ETA is `00:01:41`. The amount still rounds to `0.0/1.0 GiB` at that point. The raw counters drive progress and verification.

The fixed-clock comparison combined five totals, four rates, four styles, fresh and resumed transfers, and early and late totals. The old wheel lost rate precision in 256 of 320 cases. The new one passed all 320 on each of Python 3.9, 3.12 and 3.14. A stream with an unknown total also kept its rate when the counter crossed 1 GiB. No changes to the manager's calls were needed.

The upstream suite ran 506 tests per interpreter on macOS Intel, with one platform skip each. All 170 Venv Recipes tests passed on Python 3.12 and 3.14. GitHub CLI resumed, rejected a corrupted archive and handled cancellation. Lean verified 18,687 files twice, launched Lean and Lake offline and cleaned up. The comparison kept the shorter command labels and disabled ETA on file-count phases. The [upstream CI run](https://github.com/Kerrigan29a/py_ansi_footer/actions/runs/51435725687) also passed on Windows and Linux.

Run the upstream example directly from the verified ZIP in a terminal. It simulates a resumed 1 GiB image and a 64 MiB patch without network access.

```sh
python3 dist/footer-preview-dbdd1ec/run.py --rates
```
