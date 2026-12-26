# Lean 4 and Lake · venv-lean4

This unofficial package manages [Lean 4 releases](https://github.com/leanprover/lean4/releases) inside one virtual environment. The `venv-lean4` wheel contains the manager and launchers. **By default, the first call to either `lean` or `lake` downloads the Lean SDK.**

## Install from PyPI

Use Python 3.9 or later. The version in the install command identifies the manager. You can choose the Lean 4 version separately.

```bash
uv venv .venv
source .venv/bin/activate
uv pip install --only-binary=:all: venv-lean4==0.4.1
lean --version
lake --version
```

On Windows, replace `source .venv/bin/activate` with `.\.venv\Scripts\Activate.ps1` in PowerShell. If this release is only available on TestPyPI, follow the preview instructions below.

Installing by name trusts the manager and its dependencies. For [installation by hash](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#install-from-an-approved-lock), obtain [requirements.txt](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/lean/requirements.txt) from a reviewed commit matching this release before running any package code.

## First run

When you run `lean --version` in a fresh environment, the manager handles the installation automatically.

1. Looks up the latest stable Lean 4 release on GitHub.
2. Downloads the official SDK archive for your operating system and CPU architecture.
3. Checks the SHA-256 of the archive against the value published in the release metadata.
4. Extracts the SDK, including Lean and Lake, into the virtual environment.
5. Reads the installed files back and compares them with the inventory recorded during extraction.
6. Activates that SDK for this environment and runs `lean --version`.

The next command, `lake --version`, checks the local Lake executable and reuses the same SDK. The manager can launch both tools offline and keeps the selected SDK until you change it. Run `venv-lean4 use stable` to update explicitly.

To choose a specific release from the start, run `venv-lean4 use 4.37.1` after installing the manager and before `lean --version`.

If `Check SHA-256` or `Check files` fails, the manager stops before running the tool.

On an interactive terminal, `ansi-footer` shows progress on standard error. Redirecting standard error disables the display. Press Ctrl+C during a download to stop with exit status 130. The previous selection stays active. Repeat the command to resume when the server supports it.

## Use the version manager

Use `lean` and `lake` for everyday work. Run `venv-lean4` with a subcommand to manage Lean 4 in the active virtual environment. For help, run `venv-lean4 --help` or `venv-lean4 use --help`.

| Command | What it does |
|---|---|
| `venv-lean4 list` | List stable releases and flag missing archives or hashes for this platform. |
| `venv-lean4 list --all` | Include prereleases. Use the exact version shown to select one. |
| `venv-lean4 info` | Show the SHA-256 and URL for the latest stable archive without installing it. |
| `venv-lean4 info 4.37.1` | Inspect a specific release before downloading it. |
| `venv-lean4 list --installed` | List local versions offline. An asterisk marks the active version. |
| `venv-lean4 current` | Print the active Lean 4 version offline. Reports an error if none is selected. |
| `venv-lean4 use 4.37.1` | Install and select this version, or switch back to it offline if already installed. |
| `venv-lean4 use stable` | Look up the latest stable release and select it after verification. |
| `venv-lean4 check` | Verify every file in the active SDK, including libraries, against the local inventory. |
| `venv-lean4 remove 4.37.1` | Preview the directory to delete. Only inactive versions can be removed. |
| `venv-lean4 remove 4.37.1 --apply` | Delete that inactive version and keep the others. |

Several versions can coexist. `use` prints the selected version without running Lean 4. If verification fails, the previous selection stays active. To switch back after an update, find the previous version with `venv-lean4 list --installed` and select it with `venv-lean4 use VERSION`.

The manager follows the [latest upstream release](https://github.com/leanprover/lean4/releases/latest). It excludes drafts and prereleases by default. If your project specifies `leanprover/lean4:v4.37.1` in `lean-toolchain`, run `venv-lean4 use 4.37.1`. The manager does not read that file or invoke Elan.

## Verify and repeat an installation

Normal launches check the installation record and the requested executable. For a full scan, `venv-lean4 check` chooses the number of hashing threads automatically (`--jobs auto`). Use `venv-lean4 check --jobs 1` for a sequential scan or specify a count from 1 to 32.

| Command | When to use it |
|---|---|
| `venv-lean4 lock > lean-sdk.lock.json` | Verify the active installation and save its version, platform, URL and hashes as JSON. |
| `venv-lean4 check --lock lean-sdk.lock.json` | Check that the active version and all installed files match an approved lock. |
| `venv-lean4 use --lock lean-sdk.lock.json` | Reproduce that installation in another environment on the same platform. |
| `venv-lean4 use --lock lean-sdk.lock.json --archive "$ARCHIVE"` | Install offline using the lock and a local copy of the official archive. |

Write the lock to a new file outside the virtual environment. A locally generated lock records what you installed. For independent assurance before the first launch, [derive a lock from a verified archive](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#derive-an-sdk-lock-independently) or review a [reference lock for your platform](https://github.com/Kerrigan29a/venv-recipes/tree/main/recipes/lean/locks/4.37.1/).

You can also pin just the archive. Set `APPROVED_SHA256` to an independently verified digest (64 lowercase hexadecimal digits). For offline use, set `ARCHIVE` to the local path of the official archive for your platform. Choose one command for a fresh environment.

| Command | What it checks |
|---|---|
| `venv-lean4 use 4.37.1 --sha256 "$APPROVED_SHA256"` | Download the exact version and require your hash. A conflicting published hash stops installation. |
| `venv-lean4 use 4.37.1 --archive "$ARCHIVE" --sha256 "$APPROVED_SHA256"` | Verify the local archive against your hash without contacting the release server. |

A lock already supplies the version and hash. Use `--lock` on its own or with `--archive`.

### How the manager verifies downloads

The manager checks the complete archive against the SHA-256 in the [official release metadata](https://api.github.com/repos/leanprover/lean4/releases/latest) before extraction. It selects a specific filename under the requested release tag. The upstream server provides both the hash and the download, so a compromised release could satisfy that check.

The GitHub API can rate-limit discovery. Already installed SDKs remain usable offline.

## Interrupted downloads

Run the same command again. The progress percentage includes previously downloaded bytes. The speed counts only new bytes. The manager keeps unfinished downloads under `<venv>/var/venv-recipes/venv-lean4/cache/downloads/`, keyed by the expected SHA-256. It requests the remaining bytes from the official release. If the server ignores the range, the manager starts over. The entire file must match the approved hash before extraction. No signed redirect URLs are saved.

Transient failures get up to three retries with increasing delays. If the connection stays down, you can retry later. The previous working SDK stays selected until the replacement passes verification. Use an exact version or a lock to continue the same release if the upstream stable version has changed.

If extraction fails, for example when the disk fills up, the manager keeps the downloaded archive. Fix the problem and repeat the command. A complete cached archive and a matching SDK lock let you retry offline. The manager rechecks the entire file first.

To discard an interrupted download or leftover extraction files, stop all installations, preview `venv-lean4 clean` and add `--apply` to clear caches and temporary files. For an unreliable or offline connection, you can also bring a complete archive from another machine and use `--archive` with an approved SDK lock.

## Compatibility and size

The SDK must support the host and its system libraries. The manager selects the OS and CPU seen by Python. The macOS 13 minimum is provisional. For scale, the [4.37.1 release](https://github.com/leanprover/lean4/releases/tag/v4.37.1) has these compressed sizes.

| Host | Archive suffix | Download | 4.37.1 SDK lock |
|---|---|---:|---|
| macOS Intel | `darwin.tar.zst` | 700.3 MB | [macosx_13_0_x86_64](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/lean/locks/4.37.1/macosx_13_0_x86_64.json) |
| macOS Apple silicon | `darwin_aarch64.tar.zst` | 690.2 MB | [macosx_13_0_arm64](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/lean/locks/4.37.1/macosx_13_0_arm64.json) |
| Linux x86-64 | `linux.tar.zst` | 661.2 MB | [linux_x86_64](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/lean/locks/4.37.1/linux_x86_64.json) |
| Linux ARM64 | `linux_aarch64.tar.zst` | 663.4 MB | [linux_aarch64](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/lean/locks/4.37.1/linux_aarch64.json) |
| Windows x86-64 | `windows.tar.zst` | 688.2 MB | [win_amd64](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/lean/locks/4.37.1/win_amd64.json) |

The optional locks record the archive and installed tree measured for each platform. Save the matching JSON file from a trusted revision and review it against independent evidence. Use `venv-lean4 use --lock PATH` and `venv-lean4 check --lock PATH` to reproduce that measurement. The links point to a branch that can change. They provide no independent signature from the Lean project.

Allow space for the archive and unpacked SDK at the same time. On macOS Intel the 4.37.1 SDK uses about 3.5 GB after installation. Multiple versions occupy separate directories.

The launchers expose `lean`, `lake` and `leanc`. The `leanmake` command requires Unix. The [built-in `leanchecker`](https://github.com/leanprover/lean4checker#readme) requires the 4.28.0 series or later. Some older releases reuse filenames. For example, [4.20.1](https://github.com/leanprover/lean4/releases/tag/v4.20.1) uses a 4.20.0 filename. On macOS Intel, `lean --version` also reported 4.20.0, with the correct 4.20.1 commit `b02228b03f65`. Check the tag and digest in the lock.

## Environment variables

| Setting | Effect |
|---|---|
| `VENV_RECIPES_PROGRESS=auto` | Use the default progress display. Choose `dark`, `light`, `ascii`, `plain` (text counter) or `off` (silent) to override it. |
| `NO_COLOR=1` | Keep Unicode symbols without color. |
| `VENV_RECIPES_OFFLINE=1` | Disable network access for the manager. Lean, Lake and project code can still use the network. |
| `VENV_RECIPES_VERIFY_SDK=1` | Check all installed files of the active version on every launch. |
| `VENV_RECIPES_USE_SYSTEM=1` | Use the usual Lean and Lake settings and disable project output tracking. The selected version stays inside the virtual environment. |

## Storage and cleanup

Private state lives under `<venv>/var/venv-recipes/venv-lean4/`. The `active` file selects a directory under `versions/`. Each version holds its SDK, receipt and lock. The manager discards the temporary archive after installation. The launcher redirects [Lake configuration and caches](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Lake/), Mathlib cache and Elan home to `config/lake.toml`, `cache/lake`, `cache/mathlib` and `data/elan`. Ordinary paths include `~/.lake/config.toml`, `~/.cache/lake`, `~/.cache/mathlib` and `~/.elan`.

The launcher remembers the project directory and metadata for newly generated Lake outputs. The report checks `.lake/build`, `.lake/config`, `.lake/packages` and `lake-manifest.json` for known projects, even when you run cleanup elsewhere. These sizes can include shared files. For an inventory from an earlier release, specify its original project directory explicitly.

**Before deleting the environment**, stop running tools and run `venv-lean4 clean`. The offline preview shows the logical size of what it would remove and keep. Review external items manually. Adding `--apply` deletes only the selected items. The older `venv-lean4-clean` entry point accepts the same flags.

| Scope | Preview | Delete |
|---|---|---|
| Recorded Lake outputs | `venv-lean4 clean --project .` | `venv-lean4 clean --project . --apply` |
| Caches and temporary files | `venv-lean4 clean` | `venv-lean4 clean --apply` |
| All managed versions, settings and data | `venv-lean4 clean --all` | `venv-lean4 clean --all --apply` |

Use `venv-lean4 clean --project DIR` **before** removing the inventory. Only files recorded as new under `.lake/build` and `.lake/config` with matching file identity, size and timestamps are eligible. The cleaner keeps edited files, dependencies and manifests. It removes recorded directories only when empty. If a scan is incomplete, the launcher warns you and adds no deletion candidates for that run.

Use the project root or pass a leading `lake --dir=DIR` when building. Avoid concurrent writers. Custom output directories and child programs can escape tracking.

Full cleanup erases local inventories. Uninstalling the wheel alone leaves private state behind. For a disposable installation, use `uv --no-cache --no-python-downloads pip install` or `python -m pip install --no-cache-dir` with the same package arguments. See the [storage limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md). A virtual environment does not sandbox Lean, Lake or project code.

## Reproduce the manager offline

Use a trusted copy of [Venv Recipes](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#verify-a-manager) from the matching release commit and a separately approved manifest digest. A digest copied from an untrusted package page cannot authenticate that package.

```bash
python3.14 -m venv_recipes verify-manager venv_lean4-0.4.1-py3-none-any.whl \
  --manifest-sha256 8fc0634bcc9241923a023e57830d022df503f3b58ae0c0b3fdc9f7dee456a6d3 \
  --readme recipes/lean/README.md --requirements verified.txt
```

The verifier reconstructs the wheel without importing the received package or [Lake plugin](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/lean/plugin.py). The manifest binds the distribution version, upstream repository, naming rules, redirect hosts, launcher settings and plugin hash. Future SDKs have separate locks. For later changes to the interpreter environment, use an [external audit](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#check-an-installed-environment-for-changes).

## TestPyPI preview

Check that this version is available on [TestPyPI](https://test.pypi.org/project/venv-lean4/). In a fresh environment, install dependencies from PyPI first and fetch only the manager from TestPyPI.

```bash
uv venv --python 3.14 .venv
source .venv/bin/activate
uv --no-config pip install --only-binary=:all: ansi-footer==0.9.0
uv --no-config pip install --default-index https://test.pypi.org/simple/ --only-binary=:all: --no-deps venv-lean4==0.4.1
lean --version
lake --version
```

The example uses a Python 3.14 build with `compression.zstd`. For TestPyPI on Python 3.9, install `backports.zstd==1.3.0` from PyPI alongside `ansi-footer`. On Python 3.10–3.13 use `backports.zstd==1.9.0`. A regular PyPI installation selects the decoder automatically.
