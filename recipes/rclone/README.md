# rclone · venv-rclone

This unofficial Python package manages [rclone releases](https://github.com/rclone/rclone/releases) in a virtual environment. The wheel contains the manager and launchers. **The first tool invocation downloads the `rclone` executable and the license section from `README.txt`** for the current host. It selects the latest stable version unless you choose one first. The environment keeps that selection until you change it.

## Install

Use Python 3.9 or newer. The package version identifies the manager, independently of upstream releases. For a [TestPyPI preview](https://test.pypi.org/project/venv-rclone/), check that the manager version is available, install dependencies from PyPI first and keep the two indexes separate.

```sh
uv venv .venv
source .venv/bin/activate
uv --no-config pip install --only-binary=:all: ansi-footer==0.8.0
uv --no-config pip install --default-index https://test.pypi.org/simple/ --only-binary=:all: --no-deps venv-rclone==0.3.0
rclone version
```

On Windows, activate with `.\.venv\Scripts\Activate.ps1` in PowerShell. Once the same release is available on PyPI, use `uv pip install --only-binary=:all: venv-rclone==0.3.0` in a fresh environment.

Installing by name trusts the manager and its dependencies. For [installation by hash](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#install-from-an-approved-lock), obtain [requirements.txt](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/rclone/requirements.txt) from a reviewed commit matching this release before running any package code.

On first installation, `Check SHA-256` verifies the archive before extraction. `Check files` then reads the installed files and compares them with the inventory. A resumed download counts saved bytes in the percentage and only new bytes in the speed.

Progress uses `ansi-footer` on interactive standard error. Set `VENV_RECIPES_PROGRESS` to `auto` (default), `dark`, `light`, `ascii`, `plain` for a text counter or `off` for silence. Set `NO_COLOR=1` to keep Unicode without color. Redirecting standard error disables the display.

## Manage versions

```sh
venv-rclone list
venv-rclone list --all
venv-rclone info 1.76.1
venv-rclone use 1.76.1
venv-rclone current
venv-rclone check
venv-rclone list --installed
venv-rclone use stable
```

`list` shows stable versions and `--all` includes previews. `info` prints the hash and download URL without installing the tool. `use` verifies the download before changing the active version. A failed upgrade leaves the previous selection active. Switch to an installed version offline with `use VERSION`. Preview removal of an inactive version with `remove VERSION` and add `--apply` to delete it.

## Verify the download

The default comes from [rclone's latest release](https://github.com/rclone/rclone/releases/latest). For current releases the manager verifies the SHA-256 of `SHA256SUMS` against the GitHub release metadata, then checks the exact ZIP name and digest against that list and the asset metadata. GitHub API limits can affect discovery.

**The manager does not authenticate the OpenPGP signature.** The same release account can replace both an archive and its hashes. For a separate signing check, follow [rclone's instructions](https://rclone.org/release_signing/) with a key fingerprint you trust independently. Use the approved digest for the exact ZIP before running rclone.

The manager checks the complete archive before extraction. It verifies the requested executable on each launch. `venv-rclone check` verifies all installed files for the active version. Set `VENV_RECIPES_VERIFY_SDK=1` for a full check on every launch.

For a stronger first install, use `venv-rclone use 1.76.1 --sha256 "$APPROVED_SHA256"` or a trusted [platform-specific lock](https://github.com/Kerrigan29a/venv-recipes/tree/main/recipes/rclone/locks/1.76.1/). Review the lock independently, save it outside the environment as `tool.lock.json` and run these commands before launching the tool.

```sh
venv-rclone use --lock tool.lock.json
venv-rclone check --lock tool.lock.json
```

Add `--archive PATH` to the first command for an offline install. `venv-rclone lock` verifies an existing installation and prints its lock. This records what you observed. See [independent verification](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#verify-the-sdk) to derive a lock from a trusted archive.

To reconstruct the manager itself before installation, use a trusted generator and matching README with the downloaded wheel.

```sh
venv-recipes verify-manager venv_rclone-0.3.0-py3-none-any.whl --manifest-sha256 f63f9e06a98238d15a386b3ddeacaa21cced6074d3e8fe4b5d772f22986662cd --readme recipes/rclone/README.md
```

## Platforms and downloads

Targets include macOS on Intel and Apple silicon, Windows on x86, x86-64 and ARM64, and Linux on x86, x86-64, ARMv5, ARMv6, ARMv7 and ARM64. The macOS 15 minimum is provisional. The 1.76.1 binaries declare macOS 26, so test your deployment before relying on an older OS.

The manager selects from 11 host targets. The [generator](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/recipes.md#upstream-archives) can fetch additional builds listed in the [catalog](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/README.md).

At 1.76.1, the macOS and Linux x86-64 and ARM64 archives and the Windows x86-64 archive were about 27–34 MiB. Allow additional space for extraction and installed versions. Retry an interrupted download with the same command. The manager keeps partial files under `cache/downloads` by SHA-256, requests missing bytes when supported and checks the whole file again. Set `VENV_RECIPES_OFFLINE=1` to disable network access by the manager. The native tool can still use the network.

## Storage and cleanup

Paths below are relative to `<venv>/var/venv-recipes/venv-rclone/`. Each release has its own `versions/<version>/tree`. Set `VENV_RECIPES_USE_SYSTEM=1` for one invocation with ordinary storage settings.

Run `rclone config paths` to inspect the effective paths. The remotes file is `config/rclone.conf`. Temporary files use `tmp`. The VFS cache lives under `data/rclone` and bisync state under `state/bisync` so that routine cleanup preserves both. Existing remotes are hidden by default. Configuration can contain credentials. Back it up securely before deleting it.

The [ordinary locations](https://rclone.org/docs/#config-config-file) include a file beside the executable, `~/.config/rclone/rclone.conf`, legacy `~/.rclone.conf` or Windows AppData. Cache defaults include `~/.cache/rclone`, `~/Library/Caches/rclone` and Windows LocalAppData. Flags such as `--config`, `--cache-dir`, `--temp-dir`, `--workdir` and `--log-file` can write elsewhere. Use absolute paths for data because the child process has a private home.

**Unmount and finish pending transfers before deleting state or the virtual environment.** A VFS cache can hold unsent files. Removing bisync state can require a resync. The cleaner leaves local destinations, remote files, logs requested by path and provider grants untouched.

Stop all installations and running tools first. Use `venv-rclone-clean` to preview cache and temporary paths and `venv-rclone-clean --apply` to clear them. Use `venv-rclone-clean --all --apply` only to delete all private versions, configuration and data for this tool. See [cleanup and limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md).
