# Terminal progress with the public ansi-footer 0.5.0

23 December 2026 · [Manager under review](https://github.com/Kerrigan29a/venv-recipes/tree/c9b6c0ec7e70d83e6e628187921530aac397583d) · [Earlier experiment](terminal-progress.md) · [Released library](https://pypi.org/project/ansi-footer/0.5.0/)

## Recommendation

Keep the four installation steps. Give the public [`auto_refresh`](https://www.javierescalada.es/py_ansi_footer/examples/refresh.html) one footer for the entire operation, including blocking reads and retry delays. Replace the manager's private terminal writer after testing the integration on native runners. Retain the hashing pool, the manager's verification decisions and a small formatter for byte quantities.

## Same version, different artifacts

Both wheels are called `ansi_footer-0.5.0-py3-none-any.whl`. Their SHA-256 digests differ.

| Wheel | SHA-256 |
|---|---|
| [Earlier build](https://github.com/Kerrigan29a/py_ansi_footer/actions/runs/51192365581) used in PR 12 | `82fb717142bc4ad11d7f0569b2e4f1ef34bd87f0658140f7b68d1b9188d09c42` |
| [Published wheel](https://pypi.org/project/ansi-footer/0.5.0/#files) | `90e0061410ffca0bec88a46caebc73b954847f1b832befd642f25151751d5e39` |

All 27 package files in the published wheel matched both the PyPI source archive and [the tagged source](https://github.com/Kerrigan29a/py_ansi_footer/tree/999d41bf50d8cf746da9dc1d108b30691f46b15b/src/ansi_footer). The public wheel supports Python 3.9 and accepts the existing `wcwidth==0.8.5` pin.

The original gh requirements failed a clean offline `uv pip install --require-hashes` against the published wheel. All four recipes pin the earlier build. In temporary copies, replacing just that digest allowed all four managers to install and list installed releases on Python 3.9 and 3.14. A full local gh installation also passed the SDK lock check, produced clean lock JSON and launched quietly. Changing the digest alone leaves the manager's own scheduler in charge.

Before merging, replace the four dependency pins, regenerate manager digests for any runtime changes and exercise a real hash-checked install from the reviewed wheel set. The synthetic portability test installs with `--no-deps`. It cannot detect this mismatch.

## Interaction design

| Situation | What to show |
|---|---|
| Quick launch | Leave the fast path quiet. Check the executable as usual. Start the UI lazily if the check takes time. |
| First install | One header with the tool, resolved version, platform and total elapsed time. Use a manual `Group` with stable `Slot` rows. Show one active indicator. |
| Download | Keep byte precision. Display MiB, rate and a transfer-only ETA when enough space and samples are available. With no length, show the measured count and rate. Use `set_total()` if the length becomes known in the same attempt. |
| Interruption | Preserve the position during backoff. Replace the rate with a countdown. On a confirmed range response create a new meter initialized at the accepted offset. A full restart resets both the position and the sample window. |
| Check SHA-256 | Reading the last byte ends the count. Mark success only after comparing the digest. Name the actual evidence, such as a lock, an explicit digest or the upstream release. |
| Extract | Use the file count from a previously verified receipt for this exact archive and installation layout when available. Otherwise start with `Progress(total=None, unit="files")`. Avoid a preliminary traversal. Finish only after extraction and the receipt checks succeed. |
| Check files | Use the receipt count and one aggregate progress bar. A complete count can still precede a mismatch. Report installation success only after the release is selected. |
| Small terminal | Prefer the active step to the history. The library's overflow summary keeps leading rows, which can hide the current operation. Re-evaluate the layout during rendering, even during a blocked read. |

Keep one [progress meter](https://www.javierescalada.es/py_ansi_footer/examples/progress.html) per phase and transfer attempt. The current manager recreates widgets during layout refreshes. Doing that with the new rate and ETA calculations repeatedly resets the measurement window. A 500 MiB offset followed by 20 MiB in two seconds on a 1,000 MiB transfer correctly produced a 48-second estimate.

The stock meter takes integer units. At 80 columns, `545259520/1048576000 B` and `10485760.0 B/s` leave little room for a bar. Converting both inputs to integer MiB loses precision. Keep the underlying counts in bytes and format the quantities at display time. A public count and rate formatting hook in ansi-footer could eventually replace the custom byte row.

Use [`Subtotals`](https://www.javierescalada.es/py_ansi_footer/examples/subtotals.html) for a future batch report with mutually exclusive outcomes. A retried download is still a single item. A sequential pipeline with unknown future durations cannot justify an overall ETA. File counts during extraction and checks have different meanings.

### Progress in the local preview

Leave one space between each active task name and its bar. Align the platform and all completed results in one column, accounting for the heading's missing status marker and the extra indentation on the installation steps. Elapsed times stay flush right. The default preview uses MiB and MiB/s. Use `--native` to compare raw byte counters.

The SDK lock contains a digest of a receipt. A digest alone cannot reveal the file count. The preview keeps a small copy of each previously measured receipt and checks its SHA-256 against the lock and its archive field against the expected archive digest. Missing or mismatched copies leave the total unknown. The installer still derives and verifies a fresh receipt. A new release without a prior measurement should show a running count and rate.

Counting entries in the Lean 4.37.1 macOS Intel tarball took 30.2 seconds in one local Python 3.14 run. The streaming reader consumed all 700,290,143 compressed bytes before reporting 18,687 regular files and 654 directories. Reading the gh 2.108.0 ZIP directory took about 3 ms, but its 245 files produced just two installed files. Filtering and link handling matter. A file-based ETA can drift when large files occur in clusters.

The `Check lock` row starts at zero using the count from the completed installation scan. The independent `check --lock` process reports its own completed file counts to the parent. Only the parent draws. A full bar means all files have been read. The check mark waits for the verifier to accept the result. Offline runs advance once per successful version check. Neither `Install manager` nor `Clean up` exposes a total. Both use a moving block across the available track and a right-aligned elapsed timer.

### Upstream replies and integration decisions

On 23 December 2026, issues #10–15 were open. The replies describe design directions. The preview still uses the published 0.5.0 wheel. [#9](https://github.com/Kerrigan29a/py_ansi_footer/issues/9#issuecomment-8004580056) confirms that `show_marker=False` has been available since 0.4.0. The preview already uses it on structural groups.

| Reply | Assessment for Venv Recipes |
|---|---|
| [#10 · Narrow progress rows](https://github.com/Kerrigan29a/py_ansi_footer/issues/10#issuecomment-8004616788) | Confirmed layout bug. Keep the compact fallback until native 24-cell rows retain 0%, 48% and 100% for 1, 9,000 and 18,687 files out of 18,687. Check group indentation and resizing too. |
| [#11 · Duration formatting](https://github.com/Kerrigan29a/py_ansi_footer/issues/11#issuecomment-8004618643) | Public helpers would remove duplicate formatting. Require fractional inputs. At 65.4 seconds the elapsed clock should show `00:01:05` and ETA `00:01:06`. Keep retry accounting in the application. |
| [#12 · Byte quantities and rates](https://github.com/Kerrigan29a/py_ansi_footer/issues/12#issuecomment-8004619624) | Highest payoff for the installer. An opt-in byte mode is sufficient. Verify the resumed rate, ETA, late totals and final byte before removing the custom byte row. Keep transfer and retry policy in the manager. |
| [#13 · Available rows](https://github.com/Kerrigan29a/py_ansi_footer/issues/13#issuecomment-8004620633) | Prototype a single adaptive root with the current frame's row budget. Our panel already owns the entire tree. A second terminal query can disagree with the renderer on the first frame after a resize. |
| [#14 · Indeterminate activity](https://github.com/Kerrigan29a/py_ansi_footer/issues/14#issuecomment-8004621749) | A documented custom widget is sufficient for now. Our moving block uses monotonic time and the existing refresh loop. Compare the proposed `ProgressStyle.head` on the right edge when empty track follows the block. |
| [#15 · Current item](https://github.com/Kerrigan29a/py_ansi_footer/issues/15#issuecomment-8004622817) | Keep a single meter. The preview now derives the command from its current count under the panel lock. A public atomic label update would be useful for other layouts. Our one-line layout can keep its own optional suffix. |

For #13 the preview uses 10 live rows for the full tree, six for the collapsed tree and one for the active task. A budget of zero should suppress the live view. A single root lets the application allocate rows among children. With `clear_on_exit=False`, let the root distinguish final output from a live frame. The final summary can scroll and should keep the measured width without the live height cap.

For #15 I compared the current suffix with a static label matching the proposed text. The proposed update API is unavailable in 0.5.0. With a two-cell group prefix, the ratio first appeared at 21 columns with the suffix and 38 with the full label across the four built-in styles. At 32 columns the two layouts render as follows.

```text
╰ ⠋ Run offline ━━━╸─── 1/2 lake
╰ ⠋ Run offline · lake --versio…
```

Keep the task name stable and drop `--version` and then the command before sacrificing the count. Changing the label and count together would address the timing issue, but the renderer would also need to preserve the count when shortening the label.

## Terminal ownership

- Route the footer and complete, newline-terminated notices to stderr. Reserve stdout for command results. Keep input untouched. Preserve the existing style overrides, plain mode and silent redirected behavior.
- Decide color per output stream. For a colored style, check nonempty `NO_COLOR` first, then nonempty `FORCE_COLOR`, then `TERM=dumb`, then `stream.isatty()`. Fall back to plain text if the stream cannot report its status. Forcing color can affect a static summary. It never enables cursor movement or a background query on a pipe. The interactive demo probes the background before starting the renderer. A launcher must preserve keystrokes for the child program.
- On POSIX terminals with PTY support, [the relay](https://github.com/Kerrigan29a/py_ansi_footer/blob/v0.5.0/src/ansi_footer/_relay.py) temporarily routes matching standard descriptors for the whole process. An unfinished line suspends drawing. Saved descriptor duplicates and writes directly to the terminal bypass it. Windows uses a native console write for each complete frame. Other streams can still require explicit coordination.
- Built-in widgets synchronize their own state. Protect a custom widget's snapshot and related multi-row transitions together. Let the coordinator issue notices if several workers could write at once. The footer cannot serialize unrelated writers with one another.
- Stop refreshing and finish the footer before emitting JSON, prompting or launching the user's tool. A display failure must preserve the work's exception. Handle a failure on entry separately from a failure on exit so a completed installation is never repeated.

The public helper [starts a timer](https://github.com/Kerrigan29a/py_ansi_footer/blob/v0.5.0/src/ansi_footer/refresh.py) and, on supported POSIX terminals, a relay thread. It waits for the configured interval after each draw. The observed median gap at a 400 ms setting was about 404 ms. A partial print without a newline can intentionally suspend drawing for much longer. Use complete lines for exceptional messages, keep routine phase changes in the footer and keep the live scope out of the launched program.

## Local measurements

On macOS x86-64, I ran the 14 standalone examples and exercised the dynamic pipeline in all four styles. The released wheel passed 13 refresh and eight POSIX relay tests on each of Python 3.9.6 and 3.14.11. The [library's CI](https://github.com/Kerrigan29a/py_ansi_footer/actions/runs/51376063652) also exercised Windows and Linux. The manager prototype ran locally on macOS.

With five text rows at 100 × 24 and animation disabled, 100 renders after the initial paint wrote the following UTF-8 byte counts. These measure terminal traffic only.

| Workload | Earlier build | Published wheel |
|---|---:|---:|
| Identical frames | 28,200 | 0 |
| One counter changed per frame | 28,292 | 5,692 |

The offline prototype used the original gh archive with a simulated cutoff at byte 7,972,012 of 15,944,025. The native meter floors that fraction to 49%. The readable view rounds it to 50% and reserves 100% for exact completion. The prototype kept the position visible throughout the retry, rejected a one-byte modification before extraction and restored the terminal on Ctrl+C. Across two display modes, 12 states, 27 widths, four heights and four styles, all 10,368 widget views fit their budgets.
