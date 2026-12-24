# GitHub CLI · venv-gh

This unofficial Python package manages [GitHub CLI releases](https://github.com/cli/cli/releases) in a virtual environment. The wheel contains the manager and launchers. **The first tool invocation downloads the `gh` executable and its license** for the current host. It selects the latest stable version unless you choose one first. The environment keeps that selection until you change it.

## Install

Use Python 3.9 or newer. The package version identifies the manager, independently of upstream releases. For a [TestPyPI preview](https://test.pypi.org/project/venv-gh/), check that the manager version is available, install dependencies from PyPI first and keep the two indexes separate.

```sh
uv venv .venv
source .venv/bin/activate
uv --no-config pip install --only-binary=:all: ansi-footer==0.8.0
uv --no-config pip install --default-index https://test.pypi.org/simple/ --only-binary=:all: --no-deps venv-gh==0.3.0
gh --version
```

On Windows, activate with `.\.venv\Scripts\Activate.ps1` in PowerShell. Once the same release is available on PyPI, use `uv pip install --only-binary=:all: venv-gh==0.3.0` in a fresh environment.

Installing by name trusts the manager and its dependencies. For [installation by hash](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#install-from-an-approved-lock), obtain [requirements.txt](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/gh/requirements.txt) from a reviewed commit matching this release before running any package code.

On first installation, `Check SHA-256` verifies the archive before extraction. `Check files` then reads the installed files and compares them with the inventory. A resumed download counts saved bytes in the percentage and only new bytes in the speed.

Progress uses `ansi-footer` on interactive standard error. Set `VENV_RECIPES_PROGRESS` to `auto` (default), `dark`, `light`, `ascii`, `plain` for a text counter or `off` for silence. Set `NO_COLOR=1` to keep Unicode without color. Redirecting standard error disables the display.

## Manage versions

```sh
venv-gh list
venv-gh list --all
venv-gh info 2.108.0
venv-gh use 2.108.0
venv-gh current
venv-gh check
venv-gh list --installed
venv-gh use stable
```

`list` shows stable versions and `--all` includes previews. `info` prints the hash and download URL without installing the tool. `use` verifies the download before changing the active version. A failed upgrade leaves the previous selection active. Switch to an installed version offline with `use VERSION`. Preview removal of an inactive version with `remove VERSION` and add `--apply` to delete it.

## Verify the download

The default comes from GitHub CLI's [latest release](https://github.com/cli/cli/releases/latest). For current releases the manager verifies the SHA-256 of `gh_<version>_checksums.txt` against GitHub's release metadata, then checks the exact archive name and digest against the list and the asset metadata. Only the executable and license are installed. GitHub API limits can affect discovery.

The release account controls these sources. For additional assurance, use an independently trusted installation of [gh release verify-asset](https://cli.github.com/manual/gh_release_verify-asset) when the release supports it. Approve an archive hash or lock independently before first use.

The manager checks the complete archive before extraction. It verifies the requested executable on each launch. `venv-gh check` verifies all installed files for the active version. Set `VENV_RECIPES_VERIFY_SDK=1` for a full check on every launch.

For a stronger first install, use `venv-gh use 2.108.0 --sha256 "$APPROVED_SHA256"` or a trusted [platform-specific lock](https://github.com/Kerrigan29a/venv-recipes/tree/main/recipes/gh/locks/2.108.0/). Review the lock independently, save it outside the environment as `tool.lock.json` and run these commands before launching the tool.

```sh
venv-gh use --lock tool.lock.json
venv-gh check --lock tool.lock.json
```

Add `--archive PATH` to the first command for an offline install. `venv-gh lock` verifies an existing installation and prints its lock. This records what you observed. See [independent verification](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#verify-the-sdk) to derive a lock from a trusted archive.

To reconstruct the manager itself before installation, use a trusted generator and matching README with the downloaded wheel.

```sh
venv-recipes verify-manager venv_gh-0.3.0-py3-none-any.whl --manifest-sha256 2582bf76db112cf96d28ad777ac34e63d65f34a6579f0af8e787030c08c1d612 --readme recipes/gh/README.md
```

## Platforms and downloads

Targets include macOS 13+ on Intel and Apple silicon, Linux on x86, x86-64, ARMv6 and ARM64, and Windows on x86, x86-64 and ARM64. The nine templates use tar.gz on Linux and ZIP on Windows and macOS.

At 2.108.0, the macOS and Linux x86-64 and ARM64 archives and the Windows x86-64 archive were about 13–16 MiB. Allow additional space for extraction and installed versions. Retry an interrupted download with the same command. The manager keeps partial files under `cache/downloads` by SHA-256, requests missing bytes when supported and checks the whole file again. Set `VENV_RECIPES_OFFLINE=1` to disable network access by the manager. The native tool can still use the network.

## Storage and cleanup

Paths below are relative to `<venv>/var/venv-recipes/venv-gh/`. Each release has its own `versions/<version>/tree`. Set `VENV_RECIPES_USE_SYSTEM=1` for one invocation with ordinary storage settings.

`GH_CONFIG_DIR` points at `config/gh`. The private home and XDG directories hold configuration, extensions, state, downloads and caches. The launcher disables telemetry and update notifications. Existing settings under `~/.config/gh` and Windows AppData are hidden by default. Environment tokens still work.

[Interactive login](https://cli.github.com/manual/gh_auth_login) can store a token in the system keychain or fall back to a file. **Before deleting the environment**, check `gh auth status`. If appropriate, log out with `gh auth logout --hostname github.com --user USER`. This can affect other installations using that account. Review OAuth grants separately. The cleaner leaves the keychain, Git and SSH configuration outside the environment, clones, requested downloads and external changes by extensions alone.

Stop all installations and running tools first. Use `venv-gh-clean` to preview cache and temporary paths and `venv-gh-clean --apply` to clear them. Use `venv-gh-clean --all --apply` only to delete all private versions, configuration and data for this tool. See [cleanup and limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md).
