# Complexity after the switch to managers

23 December 2026 · [Reviewed revision 9b724bc](https://github.com/Kerrigan29a/venv-recipes/tree/9b724bc497aef9ee7116e9111e59a343739abdc0) · [First review](complexity.md)

**Start with the decisions made twice.** The previous change removed the native wheel path and 2,090 net lines from the engine. A recipe comment now schedules zero uploads. Changes to packaged code now identify all affected managers. The next gains are in selecting a version once, recording an approved release once and recovering from a failed read without repeating a write.

**Changes for 0.3.0.** The [offline review](../scripts/review.py) checks public command ownership, dependency pins, examples and catalog links. [Selection](../venv_recipes/_selection.py) verifies the installed tree once on first use. Additional selectors stay in the generator. [Index confirmation](../scripts/catalog.py) now has two more chances to see a delayed record and a three-minute retry budget. All measurements below describe the earlier revision and the isolated experiments.

Following [Brooks](https://www.cs.unc.edu/techreports/86-020.pdf), I asked which decisions a replacement would still have to make. Then I removed or varied one operation at a time and checked what broke.

| User promise | Essential work | Work the implementation adds |
|---|---|---|
| A command runs the selected, verified release in this environment | Resolve a suitable release, verify the archive and installed files, serialize activation, keep the old selection on failure | Verify the same installed files twice on first launch |
| Several managers can share one venv | Assign each installed command a unique owner and isolate state | Discover command conflicts through installation order |
| A contributor can add an upstream build | Review its host, location, verification rules, layout and storage behavior | Release the installed manager for a change confined to generator commands |
| A maintainer can approve and publish exact bytes | Check the package, its approved hash and the destination independently | Synchronize repeated versions by hand and repeat unrelated jobs on a failed read |

## 1. Select and verify once per invocation

[Selection.use](https://github.com/Kerrigan29a/venv-recipes/blob/9b724bc497aef9ee7116e9111e59a343739abdc0/venv_recipes/_selection.py#L75-L162) checks the entire installed tree before activation. On first use, `launch_target` immediately checks the command or the whole tree again. A warm launch reads `active` twice. Explicitly selecting a cached version reads its lock twice.

| Operation | 0.2.0 | Temporary prototype |
|---|---:|---:|
| First launch of the four-file test SDK | 5 file hashes | 4 |
| First launch with `VENV_RECIPES_VERIFY_SDK=1` | 8 | 4 |
| Subsequent ordinary launch | 1 | 1 |
| Subsequent strict launch or standalone `check` | 4 | 4 |
| First strict launch of Lean 4.37.1 on macOS Intel | 37,374 file hashes | 18,687 |

One Lean scan read **3,497,188,916 bytes**. Both versions matched the [approved receipt](../recipes/lean/locks/4.37.1/macosx_13_0_x86_64.json). A normal subsequent launch checked the same 16,648-byte executable. These counts include installed payload verification only. The archive digest, extraction inventory and on-disk verification answer separate questions.

**Pass the requested command into first selection.** Resolve availability before downloading. In a synthetic release where the second command was introduced later, requesting it downloaded the SDK, selected it and then failed. The prototype failed before download with an empty selector. Keep the second selector check **inside the installer lock**. If another installer won, verify its selection using the requested launch mode. A simulated competing selection rejected a changed command and, in strict mode, a changed library. Never reuse a result across invocations. As with any scan, files can still change after a read.

## 2. Check the names that actually share a directory

The [catalog test](https://github.com/Kerrigan29a/venv-recipes/blob/9b724bc497aef9ee7116e9111e59a343739abdc0/tests/test_catalog.py) checks distribution names. Each [package](https://github.com/Kerrigan29a/venv-recipes/blob/9b724bc497aef9ee7116e9111e59a343739abdc0/venv_recipes/__init__.py) also protects its own manager and cleaner names. The four wheels currently export **17 distinct commands**, including managers and cleaners.

Two synthetic packages with different distribution names and the same tool command passed the planner and catalog checks. Installing the second with uv 0.14.0 replaced the first launcher. Removing the second left the first package installed with its tool command missing.

**Extend the existing uniqueness test.** Collect the exact console scripts emitted by each wheel. Reject collisions across owners after case folding, including aliases, managers and cleaners. Report both recipes. Derive ownership from the artifacts to avoid maintaining a registry. This can only cover the catalog. An unrelated package installed by the user can still claim the same command.

## 3. Keep generator-only choices out of installed policy

The [generator](https://github.com/Kerrigan29a/venv-recipes/blob/9b724bc497aef9ee7116e9111e59a343739abdc0/venv_recipes/__main__.py) supports 39 managed targets and 43 extra selectors for `targets`, `fetch` and `sdk-lock`. [Manager.settings](https://github.com/Kerrigan29a/venv-recipes/blob/9b724bc497aef9ee7116e9111e59a343739abdc0/venv_recipes/_manager.py) also serializes all 43 extras into the installed launcher and manifest. Removing a single AIX selector changed the corresponding wheel and required a new release.

I omitted all extras **only in a trial render**. All 39 managed target descriptions at the measured releases, all 20 reference locks and every console entry point still matched. The Go and rclone wheels shrank by 8,117 and 10,702 bytes. The useful saving is avoiding releases for generator-only edits.

Keep the full declaration in the recipe. Derive the installed subset once for both the manifest and launcher. Keep checking generator-only selectors against the reviewed recipe and their own archive evidence. Move volatile counts for those extras to the catalog if they would still change the packaged README. Require a test that an extra selector remains fetchable while the wheel stays identical.

## 4. Make a release a single reviewable change

The manager version occurs ten times per distribution across four files. There is one occurrence in the recipe, five in the packaged README, one in the requirement and three in the catalog. In a trial Go 0.2.1 release, updating the recipe, manifest digest and wheel pin left all five old README references in place. The planner and all three generic catalog tests accepted it. The tests also accepted a Lean requirement missing all decoder lines.

**Derive the repetitive text and validate it offline.** Use the package version and manifest to propose the install and verification examples, catalog links and expected wheel pin together. Show a diff for review. Validate required decoder versions and markers against wheel metadata and preserve independently reviewed dependency hashes. Keep the final approval outside the wheel. CI must never bless its own output.

The four wheels contain the same 12 Python modules, 94,452 bytes per wheel. A comment in `_progress.py` or `_binary.py` changed all four wheel hashes. The planner correctly stopped all four. Keep the small self-contained runtime for now. A shared installed dependency or archived template variants would add version coordination. The practical constraint is that [promotion](https://github.com/Kerrigan29a/venv-recipes/blob/9b724bc497aef9ee7116e9111e59a343739abdc0/scripts/release.py) rebuilds from current `main`. Advancing Go to 0.2.1 made a pending Go 0.2.0 promotion unavailable. Decide the fate of staged releases before merging a shared runtime update.

## 5. Recover the failed operation

On the [0.2.0 staging run](https://github.com/Kerrigan29a/venv-recipes/actions/runs/51190450424), the [first readback](https://github.com/Kerrigan29a/venv-recipes/actions/runs/51190450424/job/158109920563) could not confirm `venv-gh`. Repeating [only the verification job](https://github.com/Kerrigan29a/venv-recipes/actions/runs/51190450424/job/158113652263) confirmed the approved hash. All four TestPyPI wheels matched the local builds byte for byte. Production uploads remained disabled.

[Confirmation](https://github.com/Kerrigan29a/venv-recipes/blob/9b724bc497aef9ee7116e9111e59a343739abdc0/scripts/catalog.py) schedules reads after 0, 2, 6, 14, 30 and 60 seconds of cumulative waiting, excluding request time. With a simulated record visible at 75 seconds the current policy failed. Adding a read at 90 seconds succeeded. A conflicting digest still failed immediately. This experiment does not establish a propagation time for TestPyPI.

**Give confirmation a bounded elapsed-time budget within its job timeout.** Retry only absence and transient read failures. Keep immediate rejection of unexpected bytes. Distinguish a failed confirmation from a failed build or missing artifact in the [recovery guide](../docs/publishing.md#recover-a-partial-release). A verification retry in a production-enabled workflow may unblock a downstream publisher. Preserve the destination gates and isolated credentials.

## Scope and order

1. Add command ownership and release consistency checks, then improve confirmation recovery. These changes can leave every staged wheel untouched.
2. In the next deliberate runtime release, simplify first selection and project the installed policy from the recipe. Test upgrades from existing locks and launch behavior on Linux, macOS and Windows.
3. Keep independent wheel, archive, receipt and environment checks. Keep producer-specific rules under `recipes/`. Defer a shared runtime service, extra release database or new recipe language.

The probes ran on macOS Intel. The Lean test used Python 3.14.11, the existing official archive and local release metadata. No native command ran during measurement. The disposable selection prototype passed 50 focused manager, binary, transfer and portability tests, including synthetic installs on Python 3.9 and 3.12. The prototype ran outside the checkout. Its selection logic informed the next manager release. The release mutations, index delays and conflicting command names were isolated experiments.
