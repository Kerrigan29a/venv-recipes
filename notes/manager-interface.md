# How much manager does one virtual environment need?

24 December 2026 · Design review of [the 0.3.0 runtime](https://github.com/Kerrigan29a/venv-recipes/tree/5f35bb0e34de70b7129086746f2406aac5884fac). The local 0.3.0.post1 candidate changes packaging and documentation. The [package READMEs](../recipes/README.md) describe what works today. The interface below is a proposal.

**Keep the tool as the normal entry point. Give each package one management command.** Running `lean` should still work without learning a manager. Running `venv-lean4` should answer “What would run here?” without running Lean, downloading anything or modifying the environment. The two commands have different costs and consequences.

The unit of ownership is one tool family in one virtual environment. Lean and Lake share a selection. Go and gofmt share another. Changing directories, opening a repository or upgrading a Python wheel must never silently change either selection.

**Decisions in brief.** Keep one explicit selection operation, fold cleanup into the manager and separate local inspection from remote discovery. Make deletion require the full approval flag. Measure storage on demand. A command earns its place when removing it would lose a user outcome, weaken verification or force scripts to parse presentation text.

The proposed help groups the eight operations by the question they answer. Most users only need the first group.

```text
Choose a release     list     info     use
Inspect or repeat    current  check    lock
Reclaim space        remove   clean
```

This moves seven subcommands and one separate utility under a single name. It reduces the number of executable names and ways to express a request. It preserves all eight jobs. [Observed problems](#findings-in-the-current-implementation) and [proposed screens](#proposed-interface) follow.

## What users need

| Job | Proposed interaction | What would break if we cut it |
|---|---|---|
| Start work | Invoke the native command with its usual arguments | An extra setup step in every new environment |
| Know what will run | Invoke the manager without arguments | Even a native `--version` can start a large first download |
| Prepare CI without running upstream code | `use VERSION` or `use --lock FILE` | Installation would require executing the program |
| Inspect a release before trusting it | `list` and `info VERSION` | Users would have to reconstruct the platform, URL and hash policy |
| Test a newer release and return offline | `use stable`, then `use PREVIOUS_VERSION` | Recreating the venv also discards unrelated tools and configuration |
| Check for changes | `check`, optionally with an external lock | A normal launch checks only the requested executable and its receipt |
| Recreate a reviewed installation | `lock`, then `use --lock FILE` in another venv | A version string alone cannot bind the bytes or the installed tree |
| Recover space safely | Preview `remove VERSION` or `clean`, then add `--apply` | Deleting the entire venv can cost credentials, unsent data and other SDKs |

### Three designs considered

| Design | First launch | Reproducible CI | Offline rollback | Extra policy and state |
|---|---|---|---|---|
| One download per venv, replace in place | Simple | Possible with pins | Requires retaining the archive or another venv | A safe replacement still needs staging, verification and failure recovery |
| **Several versions, one active per venv** | Simple | Exact version or lock | One explicit switch | A selector, private version directories and explicit removal |
| Global manager with shared store and project overrides | Requires resolving precedence | Depends on configuration | Possible | Global ownership, trust in project files, concurrent users and garbage collection |

Keep the middle option. A single version saves a selector but loses a verified fallback. A shared store saves disk across projects but survives deletion of the venv. Neither trade fits the original reason for packaging these tools. Keeping multiple versions does cost space. Make that visible and let the owner decide what to delete.

## Lessons from other tools

| Source | Useful precedent | Decision here |
|---|---|---|
| [Elan's toolchain queries and garbage collection](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Managing-Toolchains-with-Elan/) | `show` connects the active toolchain with the installed set. Garbage collection previews its choices and tracks projects. | Give the user a local summary and a preview. Skip a cross-project usage database. An inactive SDK can be a deliberate rollback point. |
| [rustup proxies](https://rust-lang.github.io/rustup/concepts/proxies.html) and [overrides](https://rust-lang.github.io/rustup/overrides.html) | Native commands hide manager mechanics. Command, environment, directory, file and default selections need precedence rules. | Keep transparent launchers. Leave arguments intact, including `+…`. Avoid directory traversal and implicit version changes. |
| [mise use](https://mise.jdx.dev/cli/use.html) and [mise locks](https://mise.jdx.dev/dev-tools/mise-lock.html) | One verb can obtain and select a tool. A project can record versions and per-platform evidence. | Keep `use`. Require an explicit lock path. Never create a project configuration as a side effect. |
| [asdf commands](https://asdf-vm.com/manage/commands.html) and [uv Python versions](https://docs.astral.sh/uv/concepts/python-versions/) | asdf separates installed and available lists. uv can fetch Python on demand and restrict listings to local installations. | Keep an explicit offline query. Preserve the existing meaning of `list` for upstream discovery. The bare command covers the most common local question. |
| [Go toolchain selection](https://go.dev/doc/toolchain) | Go can delegate to another toolchain based on project settings. | Keep `GOTOOLCHAIN=local` in the Go recipe. Otherwise the version selected by the manager could differ from the one doing the work. |
| [Playwright for Python](https://playwright.dev/python/docs/browsers) | A small Python package manages externally downloaded binaries. Removal has more than one scope. | Keep preinstallation for CI. Bound even the widest private cleanup to this distribution and venv. |
| [uv cache commands](https://docs.astral.sh/uv/reference/cli/#uv-cache-size) and [cache management](https://docs.astral.sh/uv/concepts/cache/) | Size reporting and eviction answer different questions. Hard links and copy-on-write complicate estimates. | Offer a read-only size query. Never equate apparent size with bytes a deletion would free. |

## Findings in the current implementation

I exercised the real argument parsers and selection code on Python 3.14.11 on macOS, with network access disabled. The fixture used three empty SDK trees and synthetic metadata, including a copy of the [4.37.1 reference lock](../recipes/lean/locks/4.37.1/macosx_13_0_x86_64.json). I intercepted the cleanup parser before filesystem operations. No managed program, installer or destructive command ran. Usability still needs testing with people.

1. **A partial option can authorize deletion.** The [manager parser](../venv_recipes/_commands.py) interpreted `--a` on `remove` as `--apply`. The [cleaner](../venv_recipes/_runtime.py) interpreted `--al --ap` as both full scope and approval. [Python's argparse](https://docs.python.org/3/library/argparse.html#allow-abbrev) accepts unambiguous prefixes by default. In a separate parser trial, disabling abbreviations only on the parent still accepted the child's prefix. Set `allow_abbrev=False` on **every** parser, including any compatibility entry point. Require literal `--apply`.
2. **A damaged inactive version hides healthy ones.** After replacing only the inactive 4.10.0 lock with an empty JSON object, `current` still printed 4.37.1. Both list modes and the preview of `remove 4.10.0` failed with “Expected an exact upstream version”. [Selection.installed](../venv_recipes/_selection.py) fully reads every lock before returning any row. Report per-version errors, keep healthy rows visible and never automatically run, repair or delete a damaged installation.
3. **Selection and integrity are separate facts.** With a valid selector and lock but no receipt, `current` printed 4.37.1 and `check` failed. Show the selected tag, any known damage and what was checked *in this invocation*. Avoid a persistent green badge.
4. **Discovery and local inspection have very different costs.** The bare command exits 2 today. An empty `list --installed` exits 0 with no output. In the fixture it sorted 4.10.0, 4.37.1, 4.9.0 as strings. A provider spy recorded zero calls for the local list and calls to both latest and releases for the upstream list. [GitHub discovery](../venv_recipes/_releases.py) can page through history. Go reuses one catalog per command. Keep discovery out of the default summary.
5. **Invalid input can fail for the wrong reason.** Combining `--lock` with `--sha256` passes parsing and tries to open the lock before reporting the conflicting options. Validate the entire request before reading a file, resolving a release, taking an installation lock or creating directories.

## Proposed interface

The examples use Lean. The manager gets its command names, target and storage rules from the wheel. No project names belong in the shared parser. These are illustrative screens for a future release. The sample version 0.4.0 is a placeholder.

### Start with the local answer

```text
$ venv-lean4
venv-lean4  0.4.0    macOS x86_64
Environment /work/proof/.venv
Selected    none
Installed   none

lean [ARGS]             Install the latest stable release and run the tool
venv-lean4 list         Browse releases
venv-lean4 use VERSION  Select a specific release
venv-lean4 --help       Show all commands
```

```text
$ venv-lean4
venv-lean4  0.4.0    macOS x86_64
Environment /work/proof/.venv
Selected    4.37.1
Installed   4.37.1, 4.36.0
Integrity   Not checked this run

venv-lean4 check       Verify all files
venv-lean4 --size      Measure local storage
venv-lean4 use stable  Update to the latest stable release
```

The example shows the **manager version** in the heading and the **selected upstream release** below it. Read the manager version from installed distribution metadata. Use the first available launcher in the hint. Commands differ in how they report versions, as `go version` and `lean --version` illustrate. Never run either to build this display. The [Lean recipe](../recipes/lean/README.md) documents releases whose reported version differs from the tag.

Show the interpreter's actual environment path. An absolute launcher path can point outside the currently activated venv. Exit successfully for an empty environment. Bound the summary to a few version names and point to `list --installed` for the rest. Read only the selector, version directories and small metadata files. Never create state, scan the SDK tree, import the progress renderer, query a release server or execute a tool to draw this screen. If a selector is missing but installations exist, name an explicit `use VERSION` recovery step. Preserve the refusal to silently switch to stable.

### Decide which commands earn their place

| Surface | Decision and reason |
|---|---|
| Native launchers | **Keep.** First use resolves stable only in an empty environment. Verify before activation. Later launches check the receipt and requested executable, leave stdin untouched and return the native exit status. |
| Bare manager, `--help`, subcommand help | **Change the default.** Show the local overview with the next useful actions. Full help groups discovery, verification and maintenance. Keep `--help` usable without a supported SDK or state directory. No separate `status`, `show` or `doctor` alias. |
| `list`, `list --all` | **Keep.** Show upstream stable releases, opt into prereleases. Indicate the provider's stable choice, active and installed versions, missing archives and missing digests. A listing does not verify assets. Avoid one checksum request per row. |
| `list --installed` | **Keep.** Complete local enumeration for offline use and scripts. Sort numeric components naturally, preserve original spellings, handle preview suffixes deterministically. Never choose stable by sorting the display. |
| `current` | **Keep small.** A script can capture one version. A missing selection returns nonzero with empty stdout and an actionable stderr message. No headings or ANSI codes, even on a terminal. |
| `info [VERSION]` | **Keep.** A pre-download inspection of the requested archive. Omission means upstream stable, even if an older release is active. Show version, platform, full URL and expected SHA-256. A digest supplied by the release server is a claim about a download that has yet to occur. |
| `use` | **Keep one verb.** Resolve, install if missing, verify and finally activate. Never start the upstream program. Use an installed exact version offline. Retain the previous selection on failure. No separate `install`, `switch`, `update`, `rollback` or `latest` synonym. |
| `check [--lock FILE] [--jobs auto\|N]` | **Keep.** A local inventory catches changed libraries and extra files that the fast launch path skips. An external lock adds an independent comparison. Keep automatic parallelism. Document 1–32 threads only under detailed help for slow disks and diagnosis. |
| `lock` | **Keep.** Verify first, then emit the platform-specific JSON record to stdout. This is the portable output for another installation. A local observation cannot authenticate the original source. Leave approval outside the venv. |
| `remove VERSION [--apply]` | **Keep distinct.** Remove one inactive release, preserving all other releases and settings. Reject the active release. Overloading `clean VERSION` would change the object of deletion based on a positional argument. |
| `clean [--all\|--project DIR] [--apply]` | **Integrate.** Default to cache and temporary data. Full scope includes credentials and installed versions. Only a recipe with a project cleanup hook exposes `--project`. Require preview by default for every scope. |
| Separate `venv-…-clean` executables | **Retire with a documented migration.** The four wheels export nine tool launchers, four managers and four cleaners. A subcommand leaves thirteen entry points, with the same cleanup capability. Do not retain both interfaces indefinitely. |

A shorter vocabulary can make operations harder to find. Folding `current` into `list --installed --active --quiet`, `lock` into `check --write-lock`, or `info` into a dry run of `use` would save names while adding output modes and interactions. Keep the common instructions to running the tool, listing releases and selecting one. Put the rest behind help by task.

### Make the source of each installation explicit

The current parser admits twelve combinations across three selectors, an optional archive and an optional hash. Two conflict later because the lock already supplies the hash. I would support the following seven combinations for a **missing** installation. A previously completed download can satisfy an archive fetch after another full hash check.

| Request after `use` | Network work | Evidence required |
|---|---|---|
| `stable` | Resolve current stable and fetch its archive | Published release evidence |
| `VERSION` | Resolve that release and fetch its archive | Published release evidence |
| `VERSION --sha256 HASH` | Resolve that release and fetch its archive | Approved hash and agreement with available published evidence |
| `VERSION --archive PATH` | Resolve metadata only | Published digest for the local archive |
| `VERSION --archive PATH --sha256 HASH` | None | Approved hash for the local archive |
| `--lock FILE` | Fetch the pinned archive if needed, skip discovery | Approved platform, version, URL, archive and installed receipt |
| `--lock FILE --archive PATH` | None | Same lock, local archive |

Reject `stable` combined with a local archive or a supplied digest at parse time. A moving target makes the association ambiguous for a user returning to a partial download. A caller deliberately testing whether stable still matches a known digest can inspect `info` first and select the approved exact version. This gives up a one-command assertion about the current stable release. Never silently drop a pin or silently replace `stable` with a different selector.

For an already installed version, verify it before switching and honor any supplied pin. A supplied archive must never be silently ignored. Explain how to run `check` when the version already exists. The lock fixes one OS and architecture. The [pip guidance on remote hashes](https://pip.pypa.io/en/stable/topics/secure-installs/#using-hashes-from-pypi-or-other-index-servers) illustrates why a digest from the download source and one approved separately have different trust properties.

## Output, cost and failure

```text
$ venv-lean4 list --installed
  4.37.1   active
  4.10.0   damaged lock
  4.9.0    installed

$ venv-lean4 current
4.37.1

$ venv-lean4 info 4.37.1
Release   4.37.1    macOS x86_64
Archive   https://github.com/leanprover/lean4/releases/download/v4.37.1/lean-4.37.1-darwin.tar.zst
SHA-256   ec5de78c1ee5749b68de230e7181211d99ab79517b674d63f05ddeee94682b27

$ venv-lean4 check
Verified 4.37.1 against the local inventory. 18,687 files, 3.26 GiB.
```

- **Human output.** Use aligned text for lists and labelled values for `info` on a terminal. Give the active, installed and prerelease states words as well as color. Keep the URL and digest intact for copying. On narrow screens wrap the labels or move values onto separate lines. Preserve healthy rows when another version is damaged. Include the failing version and reason on stderr and return a nonzero exit status for an incomplete result.
- **Pipes.** Keep `current` and `use` as a single version, `lock` as JSON and redirected `info` as digest and URL separated by two spaces. Preserve the existing tab-separated remote list and local active marker for pipes. Keep errors and progress off stdout. Exit 2 for bad syntax, 1 for failed manager operations, 0 for successful inspection or preview. A native command still owns its own exit code. This follows the [CLI guidelines on help and output](https://clig.dev/).
- **Integrity.** The [previous Lean measurement](complexity-0.2.md) covers 3,497,188,916 payload bytes in 18,687 files, versus a 16,648-byte executable on an ordinary launch. A summary should never quietly repeat that scan. Report completed counts and bytes during `check`, naming the evidence used, either the local inventory or the supplied lock. A failed check must name what failed and preserve the installation for inspection. Avoid a cached “verified” badge or a new integrity database.
- **Storage.** Make `venv-lean4 --size` the one optional, explicitly expensive read. Show each installed version, cache, temporary files, other private data and the total. Show a scope estimate in cleanup previews using the same measurement. Sum regular file lengths without following redirected paths or junctions, label them logical bytes, and disclose unreadable paths. Exclude project files, system stores, installer caches and the Python package. An incomplete count must never become permission to delete. Reuse [file metadata](https://docs.python.org/3/library/os.html#os.stat_result.st_size) without hashing. A full `check` already reads those bytes and should accumulate its own count during that pass.
- **Progress.** Keep the four existing installation phases, the retry countdown, saved offset, byte rate for new data and estimated time only when supported by measurements. Preserve `auto`, `plain`, `off`, appearance overrides and `NO_COLOR` in the environment. Avoid another theme, timer or terminal option on every command. Don't add an interactive menu, pager or custom spinner framework.

## Other behavior worth keeping or cutting

| Capability | Recommendation |
|---|---|
| Resume, bounded retries, private staging and atomic selection | Keep automatic. Users repeat the same request after interruption. A separate resume command or network tuning panel would duplicate internal state. Verify the entire archive before decoding even after a resume. |
| Private caches, settings and temporary files | Keep by default. Keep `VENV_RECIPES_USE_SYSTEM=1` as an explicit escape hatch for existing credentials. Clearly identify this mode in diagnostics. A venv cannot sandbox native code. |
| `VENV_RECIPES_OFFLINE=1` | Keep as a policy across both launcher and manager. An archive path alone can still require metadata. The native tools retain their own network behavior. |
| `VENV_RECIPES_VERIFY_SDK=1` | Keep for full verification on every launch. The cost belongs to callers opting into it. No third verification level. |
| Project output tracking | Keep only in [Lean's plugin](../recipes/lean/plugin.py). Preserve modified files and project dependencies. Never infer ownership of arbitrary home-directory files. |
| General downloader, raw cross-platform exports, generator verification, external venv audits | Keep in [the generator](../venv_recipes/__main__.py). Avoid installing a parallel catalog client, shell integration, a self-updater or a public Python API for private wheel modules. |
| Automatic project selection, global caches, automatic pruning and background update checks | Omit. Each adds another authority over what runs, what persists or what gets removed. |
| Extra JSON modes, config files, aliases, repair and rollback commands | Defer until a concrete task cannot be completed reliably. The current lock, exact selection and stable scalar outputs already cover the demonstrated automation needs. |

## Check the design against all four tools

| Recipe | Test that distinguishes good behavior from a shorter but misleading interface |
|---|---|
| [GitHub CLI](../recipes/gh/README.md) | Previewing a full reset warns that OS keychain entries can survive it. No cleanup command logs out an account or revokes a grant. |
| [Go](../recipes/go/README.md) | A change of version affects both `go` and `gofmt`. Cleaning the module and build caches preserves user-installed tools under the private GOPATH. |
| [Lean](../recipes/lean/README.md) | Inspecting an empty venv avoids a large download. Project cleanup previews recorded Lake files before a full reset can erase the inventory. No automatic `lean-toolchain` override. |
| [rclone](../recipes/rclone/README.md) | Ordinary cleanup preserves pending VFS writes and bisync state. The full preview warns about unsent data, credentials and mounted filesystems. |

Keep the boundaries already present in the implementation. The [command parser](../venv_recipes/_commands.py) validates arguments, routes local operations and formats results. [Selection](../venv_recipes/_selection.py) owns version transitions and verification. [Launchers](../venv_recipes/_runtime.py) own storage and call the existing recipe hooks. Moving `clean` means passing parsed options into the existing cleanup operation. It needs no second copy of the deletion logic, new plugin registry or generic command framework.

## Order of work

1. **Before public release**, reject abbreviated destructive flags and conflicting sources. Validate each parser independently. Serialize deletion with installation and activation. Today the [installer lock](../venv_recipes/_download.py) lives inside `versions/` while the cleaner can delete its parent. A common lock must survive removal of the protected tree on Windows as well as Unix. It cannot protect native processes after launch. Continue requiring tools, transfers and mounts to stop before cleanup.
2. **Make errors recoverable.** Separate listing metadata from validating an installation for execution. Show an invalid directory as damaged, preserve valid entries, refuse redirected paths and never use a broken lock as authority to delete. On a failed active check, suggest explicitly selecting a different verified version. If none is available, retain the evidence and offer a fresh venv. Never prescribe a credential-erasing reset as the default remedy.
3. **Consolidate the CLI.** Route `clean` before host resolution so it still works with a missing selector or unsupported host. Keep plugin discovery local to the recipe. Migrate `venv-TOOL-clean …` to `venv-TOOL clean …`. Update [entry points](../venv_recipes/manager.py), [reserved names](../venv_recipes/__init__.py), tests and guides together. Keep the existing disk layout for installed versions and locks. Publish a migration notice for preview users before dropping the old executable.
4. **Validate the experience.** On macOS, Windows and Linux test empty, selected, offline, interrupted, damaged and busy environments. Capture both TTY and redirected output. Verify the bare command makes no network requests, writes no files and starts no child processes. Verify all seven supported source combinations and five rejected combinations. Check that the ordinary tool path passes arguments and streams unchanged. Exercise real tools separately from synthetic fixtures.
5. **Release separately.** A runtime change affects all four wheels. Use a new manager version, rebuild and verify all four independently. A documentation revision alone cannot deliver the proposed behavior.
