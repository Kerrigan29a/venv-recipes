# Lean 4 and Lake · venv-lean4

This unofficial package manages [Lean 4 releases](https://github.com/leanprover/lean4/releases) inside one virtual environment. The Python wheel contains the manager and launchers. **The first invocation of a tool downloads the latest stable SDK**, unless you select a version first. The environment keeps that selection until you explicitly change it.

## Install

Use Python 3.9 or newer. The package version identifies the manager, independently of upstream releases. For a [TestPyPI preview](https://test.pypi.org/project/venv-lean4/), check that the manager version is available, install dependencies from PyPI first and keep the two indexes separate.

```bash
uv venv --python 3.14 .venv
source .venv/bin/activate
uv --no-config pip install --only-binary=:all: ansi-footer==0.8.0
uv --no-config pip install --default-index https://test.pypi.org/simple/ --only-binary=:all: --no-deps venv-lean4==0.3.0
lean --version
lake --version
```

On Windows, activate with `.\.venv\Scripts\Activate.ps1` in PowerShell. Once the same release is available on PyPI, use `uv pip install --only-binary=:all: venv-lean4==0.3.0` in a fresh environment.

The example uses a Python 3.14 build with `compression.zstd`. For TestPyPI on Python 3.9, install `backports.zstd==1.3.0` from PyPI alongside `ansi-footer`. On Python 3.10–3.13 use `backports.zstd==1.9.0`. A regular PyPI installation selects the decoder automatically.

Installing by name trusts the manager and its dependencies. For [installation by hash](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#install-from-an-approved-lock), obtain [requirements.txt](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/lean/requirements.txt) from a reviewed commit matching this release before running any package code.

On first installation, `Check SHA-256` verifies the archive before extraction. `Check files` then reads the installed files and compares them with the inventory. A resumed download counts saved bytes in the percentage and only new bytes in the speed.

Progress uses `ansi-footer` on interactive standard error. Set `VENV_RECIPES_PROGRESS` to `auto` (default), `dark`, `light`, `ascii`, `plain` for a text counter or `off` for silence. Set `NO_COLOR=1` to keep Unicode without color. Redirecting standard error disables the display.

## Choose a version

Run these commands in the activated environment. Listing and inspecting releases do not install an SDK.

| Command | Result |
|---|---|
| `venv-lean4 list` | List stable releases. Mark the latest, the active version and archives that need an independent SHA-256. |
| `venv-lean4 list --all` | Include release candidates and earlier previews. |
| `venv-lean4 list --installed` | Show installed versions offline. An asterisk marks the active one. |
| `venv-lean4 info 4.37.1` | Show the expected archive digest and URL for this host. Omit the version to inspect the latest stable release. |
| `venv-lean4 use 4.37.1` | Install or switch to an exact release. A previously installed SDK can be selected offline. |
| `venv-lean4 use stable` | Ask the upstream project for its current stable release and select it after verification. |
| `venv-lean4 current` | Print the active upstream tag without the leading `v`. |
| `venv-lean4 check` | Verify every installed file in the selected SDK. Use `--jobs 1` for a sequential check. |

The manager follows the [upstream latest release](https://github.com/leanprover/lean4/releases/latest). It rejects a draft or prerelease as the default. To use a prerelease, specify its exact version. A failed installation leaves the previous selection active. The manager does not read a project's `lean-toolchain` file or invoke Elan. Check project requirements before running project code.

For a reproducible installation, use an exact version and an approved SHA-256 or SDK lock. The launcher checks the local receipt and selected executable on each invocation. Set `VENV_RECIPES_VERIFY_SDK=1` to read the entire SDK, including libraries, on every launch.

## Verify or repeat the SDK installation

The manager checks the complete archive against the SHA-256 in the [official release metadata](https://api.github.com/repos/leanprover/lean4/releases/latest) before extraction. It selects a specific filename under the requested release tag. The upstream server provides both the hash and the download, so a compromised release could satisfy that check.

Use `venv-lean4 use 4.37.1 --sha256 "$APPROVED_SHA256"` for an additional independent pin. A published digest must agree with it. An old release with a missing digest requires an independent pin. If no suitable archive exists, installation stops.

```bash
venv-lean4 lock > lean-sdk.lock.json
venv-lean4 check --lock lean-sdk.lock.json
```

The first command verifies the installed SDK and prints a platform-specific lock. Protect that file outside the environment. It records a previous observation. For stronger first-use assurance, [derive the lock independently](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#verify-the-sdk) using a trusted verifier and a verified official archive.

In a fresh environment on the same platform, `venv-lean4 use --lock lean-sdk.lock.json` downloads only the approved SDK and requires the expected installation digest. Add `--archive PATH` to work entirely offline. Another offline option is `venv-lean4 use 4.37.1 --archive PATH --sha256 "$APPROVED_SHA256"`. With an explicit archive and digest, you supply the trust decision.

Use `VENV_RECIPES_OFFLINE=1` to disable network access by the manager. Lake, Lean and project code can still access the network. The GitHub API can rate-limit discovery. Existing SDKs continue to work.

## Interrupted downloads

Run the same command again. The manager keeps unfinished downloads under `<venv>/var/venv-recipes/venv-lean4/cache/downloads/`, keyed by the expected SHA-256. It requests the remaining bytes from the official release. If the server ignores the range, the manager starts over. The entire file must match the approved hash before extraction. No signed redirect URLs are saved.

Transient failures get up to three retries with increasing delays. If the connection stays down, you can retry later. The previous working SDK stays selected until the replacement passes verification. Use an exact version or a lock to continue the same release if the upstream stable version has changed.

If extraction fails, for example when the disk fills up, the manager keeps the downloaded archive. Fix the problem and repeat the command. A complete cached archive and a matching SDK lock let you retry offline. The manager rechecks the entire file first.

To discard an interrupted download or leftover extraction files, stop all installations, preview `venv-lean4-clean` and add `--apply` to clear caches and temporary files. For an unreliable or offline connection, you can also bring a complete archive from another machine and use `--archive` with an approved SDK lock.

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

## Storage and cleanup

Private state lives under `<venv>/var/venv-recipes/venv-lean4/`. The `active` file selects a directory under `versions/`. Each version holds its SDK, receipt and lock. The manager discards the temporary archive after installation. The launcher redirects [Lake configuration and caches](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Lake/), Mathlib cache and Elan home to `config/lake.toml`, `cache/lake`, `cache/mathlib` and `data/elan`. Ordinary paths include `~/.lake/config.toml`, `~/.cache/lake`, `~/.cache/mathlib` and `~/.elan`. Set `VENV_RECIPES_USE_SYSTEM=1` to use ordinary settings without tracking project outputs. The SDK stays inside the virtual environment.

Stop running tools before cleanup. Each command previews changes. Add `--apply` to remove the listed files.

- Run `venv-lean4-clean --project .` **first**, in the directory used for `lake`. It identifies recorded, unchanged outputs under `.lake/build` and `.lake/config`. Existing or edited files, dependencies under `.lake/packages`, manifests, custom output paths and user code outputs can remain. New directories are removed only if empty.
- Run `venv-lean4 remove 4.37.0` to preview removing one inactive SDK.
- Run `venv-lean4-clean` for caches and temporary files.
- Run `venv-lean4-clean --all` to preview removing every SDK, private configuration, credentials and inventories. Apply before uninstalling the wheel to delete that state. Removing the entire environment removes it too. Uninstalling the Python wheel alone leaves SDKs behind.

Use a fresh environment. The retired TestPyPI preview used a different name and storage layout. See the [storage limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md). A virtual environment does not sandbox Lean, Lake or project code.

## Reproduce the manager offline

Use a trusted copy of [Venv Recipes](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#verify-a-manager) from the matching release commit and a separately approved manifest digest. A digest copied from an untrusted package page cannot authenticate that package.

```bash
python3.14 -m venv_recipes verify-manager venv_lean4-0.3.0-py3-none-any.whl \
  --manifest-sha256 926e5a4458c05c6c2552490e8fb564238687eda99e70f16d0653679545650441 \
  --readme recipes/lean/README.md --requirements verified.txt
```

The verifier reconstructs the wheel without importing the received package or [Lake plugin](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/lean/plugin.py). The manifest binds the distribution version, upstream repository, naming rules, redirect hosts, launcher settings and plugin hash. Future SDKs have separate locks. For later changes to the interpreter environment, use an [external audit](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#check-an-installed-environment-for-changes).
