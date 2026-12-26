# rclone · venv-rclone

This unofficial Python package manages [rclone releases](https://github.com/rclone/rclone/releases) in a virtual environment. The `venv-rclone` wheel contains the manager and launchers. **By default, the first call to `rclone` downloads the official executable.**

## Install from PyPI

Use Python 3.9 or later. The version in the install command identifies the manager. You can choose the rclone version separately.

```bash
uv venv .venv
source .venv/bin/activate
uv pip install --only-binary=:all: venv-rclone==0.4.1
rclone version
```

On Windows, replace `source .venv/bin/activate` with `.\.venv\Scripts\Activate.ps1` in PowerShell. If this release is only available on TestPyPI, follow the preview instructions below.

Installing by name trusts the manager and its dependencies. For [installation by hash](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#install-from-an-approved-lock), obtain [requirements.txt](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/rclone/requirements.txt) from a reviewed commit matching this release before running any package code.

## First run

When you run `rclone version` in a fresh environment, the manager handles the installation automatically.

1. Looks up the latest stable rclone release on GitHub.
2. Downloads the official ZIP archive for your operating system and CPU architecture.
3. Checks the SHA-256 of the archive against `SHA256SUMS` and the release metadata.
4. Extracts the `rclone` executable and the license section of `README.txt` into the virtual environment.
5. Reads both installed files back and compares them with the inventory recorded during extraction.
6. Activates that version for this environment and runs `rclone version`.

Later calls to `rclone` check the local executable and reuse that version. The manager can launch it offline and only switches versions when you ask. Run `venv-rclone use stable` to update explicitly.

To choose a specific release from the start, run `venv-rclone use 1.76.1` after installing the manager and before `rclone version`.

If `Check SHA-256` or `Check files` fails, the manager stops before running the tool.

On an interactive terminal, `ansi-footer` shows progress on standard error. Redirecting standard error disables the display. Press Ctrl+C during a download to stop with exit status 130. The previous selection stays active. Repeat the command to resume when the server supports it.

## Use the version manager

Use `rclone` for everyday work. Run `venv-rclone` with a subcommand to manage rclone in the active virtual environment. For help, run `venv-rclone --help` or `venv-rclone use --help`.

| Command | What it does |
|---|---|
| `venv-rclone list` | List stable releases and flag missing archives or hashes for this platform. |
| `venv-rclone list --all` | Include prereleases. Use the exact version shown to select one. |
| `venv-rclone info` | Show the SHA-256 and URL for the latest stable archive without installing it. |
| `venv-rclone info 1.76.1` | Inspect a specific release before downloading it. |
| `venv-rclone list --installed` | List local versions offline. An asterisk marks the active version. |
| `venv-rclone current` | Print the active rclone version offline. Reports an error if none is selected. |
| `venv-rclone use 1.76.1` | Install and select this version, or switch back to it offline if already installed. |
| `venv-rclone use stable` | Look up the latest stable release and select it after verification. |
| `venv-rclone check` | Verify the active executable and license against the local inventory. |
| `venv-rclone remove 1.76.1` | Preview the directory to delete. Only inactive versions can be removed. |
| `venv-rclone remove 1.76.1 --apply` | Delete that inactive version and keep the others. |

Several versions can coexist. `use` prints the selected version without running rclone. If verification fails, the previous selection stays active. To switch back after an update, find the previous version with `venv-rclone list --installed` and select it with `venv-rclone use VERSION`.

## Verify and repeat an installation

Normal launches check the installation record and the requested executable. For a full scan, `venv-rclone check` chooses the number of hashing threads automatically (`--jobs auto`). Use `venv-rclone check --jobs 1` for a sequential scan or specify a count from 1 to 32.

| Command | When to use it |
|---|---|
| `venv-rclone lock > rclone.lock.json` | Verify the active installation and save its version, platform, URL and hashes as JSON. |
| `venv-rclone check --lock rclone.lock.json` | Check that the active version and all installed files match an approved lock. |
| `venv-rclone use --lock rclone.lock.json` | Reproduce that installation in another environment on the same platform. |
| `venv-rclone use --lock rclone.lock.json --archive "$ARCHIVE"` | Install offline using the lock and a local copy of the official archive. |

Write the lock to a new file outside the virtual environment. A locally generated lock records what you installed. For independent assurance before the first launch, [derive a lock from a verified archive](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#derive-an-sdk-lock-independently) or review a [reference lock for your platform](https://github.com/Kerrigan29a/venv-recipes/tree/main/recipes/rclone/locks/1.76.1/).

You can also pin just the archive. Set `APPROVED_SHA256` to an independently verified digest (64 lowercase hexadecimal digits). For offline use, set `ARCHIVE` to the local path of the official archive for your platform. Choose one command for a fresh environment.

| Command | What it checks |
|---|---|
| `venv-rclone use 1.76.1 --sha256 "$APPROVED_SHA256"` | Download the exact version and require your hash. A conflicting published hash stops installation. |
| `venv-rclone use 1.76.1 --archive "$ARCHIVE" --sha256 "$APPROVED_SHA256"` | Verify the local archive against your hash without contacting the release server. |

A lock already supplies the version and hash. Use `--lock` on its own or with `--archive`.

### How the manager verifies downloads

The default comes from [rclone's latest release](https://github.com/rclone/rclone/releases/latest). For current releases the manager verifies the SHA-256 of `SHA256SUMS` against the GitHub release metadata, then checks the exact ZIP name and digest against that list and the asset metadata. GitHub API limits can affect discovery.

**The manager does not authenticate the OpenPGP signature.** The same release account can replace both an archive and its hashes. For a separate signing check, follow [rclone's instructions](https://rclone.org/release_signing/) with a key fingerprint you trust independently. Use the approved digest for the exact ZIP before running rclone.

## Platforms and downloads

Targets include macOS on Intel and Apple silicon, Windows on x86, x86-64 and ARM64, and Linux on x86, x86-64, ARMv5, ARMv6, ARMv7 and ARM64. The macOS 15 minimum is provisional. The 1.76.1 binaries declare macOS 26, so test your deployment before relying on an older OS.

The manager selects from 11 host targets. The [generator](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/recipes.md#upstream-archives) can fetch additional builds listed in the [catalog](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/README.md).

At 1.76.1, the macOS and Linux x86-64 and ARM64 archives and the Windows x86-64 archive were about 27–34 MiB. Allow additional space for extraction and installed versions. Retry an interrupted download with the same command. The progress percentage includes previously downloaded bytes. The speed counts only new bytes. The manager keeps partial files under `cache/downloads` by SHA-256, requests missing bytes when supported and checks the whole file again.

## Environment variables

| Setting | Effect |
|---|---|
| `VENV_RECIPES_PROGRESS=auto` | Use the default progress display. Choose `dark`, `light`, `ascii`, `plain` (text counter) or `off` (silent) to override it. |
| `NO_COLOR=1` | Keep Unicode symbols without color. |
| `VENV_RECIPES_OFFLINE=1` | Disable network access for the manager. rclone can still use the network. |
| `VENV_RECIPES_VERIFY_SDK=1` | Check all installed files of the active version on every launch. |
| `VENV_RECIPES_USE_SYSTEM=1` | Use the usual rclone configuration, remotes and caches. The selected version stays inside the virtual environment. |

## Storage and cleanup

Paths below are relative to `<venv>/var/venv-recipes/venv-rclone/`. Each release has its own `versions/<version>/tree`.

Run `rclone config paths` to inspect the effective paths. The remotes file is `config/rclone.conf`. Temporary files use `tmp`. The VFS cache lives under `data/rclone` and bisync state under `state/bisync` so that routine cleanup preserves both. Existing remotes are hidden by default. Configuration can contain credentials. Back it up securely before deleting it.

The [ordinary locations](https://rclone.org/docs/#config-config-file) include a file beside the executable, `~/.config/rclone/rclone.conf`, legacy `~/.rclone.conf` or Windows AppData. Cache defaults include `~/.cache/rclone`, `~/Library/Caches/rclone` and Windows LocalAppData. Flags such as `--config`, `--cache-dir`, `--temp-dir`, `--workdir` and `--log-file` can write elsewhere. Use absolute paths for data because the child process has a private home.

**Unmount and finish pending transfers before deleting state or the virtual environment.** A VFS cache can hold unsent files. Removing bisync state can require a resync. The cleaner leaves local destinations, remote files, logs requested by path and provider grants untouched.

For [explicit log and configuration paths](https://rclone.org/docs/), the launcher watches local files named by `--config`, `--log-file` or `RCLONE_LOG_FILE`. If a file appears or changes, the manager remembers its path and reports its current size. Check rotated logs, custom directories, transfer destinations and provider accounts separately.

**Before deleting the environment**, stop running tools and run `venv-rclone clean`. The offline preview shows the logical size of what it would remove and keep. Review external items manually. Adding `--apply` deletes only the selected items. The older `venv-rclone-clean` entry point accepts the same flags.

| Scope | Preview | Delete |
|---|---|---|
| Caches and temporary files | `venv-rclone clean` | `venv-rclone clean --apply` |
| All managed versions, settings and data | `venv-rclone clean --all` | `venv-rclone clean --all --apply` |

Full cleanup erases local inventories. Uninstalling the wheel alone leaves private state behind. For a disposable installation, use `uv --no-cache --no-python-downloads pip install` or `python -m pip install --no-cache-dir` with the same package arguments. See [cleanup and limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md).

## Reproduce the manager offline

To verify the Python wheel before installation, use a trusted copy of [Venv Recipes](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#verify-a-manager) from the matching release commit, its README and an independently approved manifest digest.

```sh
venv-recipes verify-manager venv_rclone-0.4.1-py3-none-any.whl --manifest-sha256 9dced679a084ff7cb72b7cb102c005ab6680dbbf7fd14b0f5c762e1adbc7a7ee --readme recipes/rclone/README.md
```

## TestPyPI preview

Check that this version is available on [TestPyPI](https://test.pypi.org/project/venv-rclone/). In a fresh environment, install dependencies from PyPI first and fetch only the manager from TestPyPI.

```bash
uv venv .venv
source .venv/bin/activate
uv --no-config pip install --only-binary=:all: ansi-footer==0.8.0
uv --no-config pip install --default-index https://test.pypi.org/simple/ --only-binary=:all: --no-deps venv-rclone==0.4.1
rclone version
```
