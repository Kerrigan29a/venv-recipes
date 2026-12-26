# GitHub CLI · venv-gh

This unofficial Python package manages [GitHub CLI releases](https://github.com/cli/cli/releases) in a virtual environment. The `venv-gh` wheel contains the manager and launchers. **By default, the first call to `gh` downloads the official GitHub CLI executable.**

## Install from PyPI

Use Python 3.9 or later. The version in the install command identifies the manager. You can choose the GitHub CLI version separately.

```bash
uv venv .venv
source .venv/bin/activate
uv pip install --only-binary=:all: venv-gh==0.4.1
gh --version
```

On Windows, replace `source .venv/bin/activate` with `.\.venv\Scripts\Activate.ps1` in PowerShell. If this release is only available on TestPyPI, follow the preview instructions below.

Installing by name trusts the manager and its dependencies. For [installation by hash](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#install-from-an-approved-lock), obtain [requirements.txt](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/gh/requirements.txt) from a reviewed commit matching this release before running any package code.

## First run

When you run `gh --version` in a fresh environment, the manager handles the installation automatically.

1. Looks up the latest stable GitHub CLI release on GitHub.
2. Downloads the official archive for your operating system and CPU architecture.
3. Checks the SHA-256 of the archive against the published checksums and release metadata.
4. Extracts the `gh` executable and its license into the virtual environment.
5. Reads both installed files back and compares them with the inventory recorded during extraction.
6. Activates that version for this environment and runs `gh --version`.

Later calls to `gh` check the local executable and reuse that version. The manager can launch it offline and only switches versions when you ask. Run `venv-gh use stable` to update explicitly.

To choose a specific release from the start, run `venv-gh use 2.108.0` after installing the manager and before `gh --version`.

If `Check SHA-256` or `Check files` fails, the manager stops before running the tool.

On an interactive terminal, `ansi-footer` shows progress on standard error. Redirecting standard error disables the display. Press Ctrl+C during a download to stop with exit status 130. The previous selection stays active. Repeat the command to resume when the server supports it.

## Use the version manager

Use `gh` for everyday work. Run `venv-gh` with a subcommand to manage GitHub CLI in the active virtual environment. For help, run `venv-gh --help` or `venv-gh use --help`.

| Command | What it does |
|---|---|
| `venv-gh list` | List stable releases and flag missing archives or hashes for this platform. |
| `venv-gh list --all` | Include prereleases. Use the exact version shown to select one. |
| `venv-gh info` | Show the SHA-256 and URL for the latest stable archive without installing it. |
| `venv-gh info 2.108.0` | Inspect a specific release before downloading it. |
| `venv-gh list --installed` | List local versions offline. An asterisk marks the active version. |
| `venv-gh current` | Print the active GitHub CLI version offline. Reports an error if none is selected. |
| `venv-gh use 2.108.0` | Install and select this version, or switch back to it offline if already installed. |
| `venv-gh use stable` | Look up the latest stable release and select it after verification. |
| `venv-gh check` | Verify the active executable and license against the local inventory. |
| `venv-gh remove 2.108.0` | Preview the directory to delete. Only inactive versions can be removed. |
| `venv-gh remove 2.108.0 --apply` | Delete that inactive version and keep the others. |

Several versions can coexist. `use` prints the selected version without running GitHub CLI. If verification fails, the previous selection stays active. To switch back after an update, find the previous version with `venv-gh list --installed` and select it with `venv-gh use VERSION`.

## Verify and repeat an installation

Normal launches check the installation record and the requested executable. For a full scan, `venv-gh check` chooses the number of hashing threads automatically (`--jobs auto`). Use `venv-gh check --jobs 1` for a sequential scan or specify a count from 1 to 32.

| Command | When to use it |
|---|---|
| `venv-gh lock > gh.lock.json` | Verify the active installation and save its version, platform, URL and hashes as JSON. |
| `venv-gh check --lock gh.lock.json` | Check that the active version and all installed files match an approved lock. |
| `venv-gh use --lock gh.lock.json` | Reproduce that installation in another environment on the same platform. |
| `venv-gh use --lock gh.lock.json --archive "$ARCHIVE"` | Install offline using the lock and a local copy of the official archive. |

Write the lock to a new file outside the virtual environment. A locally generated lock records what you installed. For independent assurance before the first launch, [derive a lock from a verified archive](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#derive-an-sdk-lock-independently) or review a [reference lock for your platform](https://github.com/Kerrigan29a/venv-recipes/tree/main/recipes/gh/locks/2.108.0/).

You can also pin just the archive. Set `APPROVED_SHA256` to an independently verified digest (64 lowercase hexadecimal digits). For offline use, set `ARCHIVE` to the local path of the official archive for your platform. Choose one command for a fresh environment.

| Command | What it checks |
|---|---|
| `venv-gh use 2.108.0 --sha256 "$APPROVED_SHA256"` | Download the exact version and require your hash. A conflicting published hash stops installation. |
| `venv-gh use 2.108.0 --archive "$ARCHIVE" --sha256 "$APPROVED_SHA256"` | Verify the local archive against your hash without contacting the release server. |

A lock already supplies the version and hash. Use `--lock` on its own or with `--archive`.

### How the manager verifies downloads

The default comes from GitHub CLI's [latest release](https://github.com/cli/cli/releases/latest). For current releases the manager verifies the SHA-256 of `gh_<version>_checksums.txt` against GitHub's release metadata, then checks the exact archive name and digest against the list and the asset metadata. Only the executable and license are installed. GitHub API limits can affect discovery.

The release account controls these sources. For additional assurance, use an independently trusted installation of [gh release verify-asset](https://cli.github.com/manual/gh_release_verify-asset) when the release supports it. Approve an archive hash or lock independently before first use.

## Platforms and downloads

Targets include macOS 13+ on Intel and Apple silicon, Linux on x86, x86-64, ARMv6 and ARM64, and Windows on x86, x86-64 and ARM64. The nine templates use tar.gz on Linux and ZIP on Windows and macOS.

At 2.108.0, the macOS and Linux x86-64 and ARM64 archives and the Windows x86-64 archive were about 13–16 MiB. Allow additional space for extraction and installed versions. Retry an interrupted download with the same command. The progress percentage includes previously downloaded bytes. The speed counts only new bytes. The manager keeps partial files under `cache/downloads` by SHA-256, requests missing bytes when supported and checks the whole file again.

## Environment variables

| Setting | Effect |
|---|---|
| `VENV_RECIPES_PROGRESS=auto` | Use the default progress display. Choose `dark`, `light`, `ascii`, `plain` (text counter) or `off` (silent) to override it. |
| `NO_COLOR=1` | Keep Unicode symbols without color. |
| `VENV_RECIPES_OFFLINE=1` | Disable network access for the manager. GitHub CLI can still use the network. |
| `VENV_RECIPES_VERIFY_SDK=1` | Check all installed files of the active version on every launch. |
| `VENV_RECIPES_USE_SYSTEM=1` | Use the usual GitHub CLI settings and credentials. The selected version stays inside the virtual environment. |

## Storage and cleanup

Paths below are relative to `<venv>/var/venv-recipes/venv-gh/`. Each release has its own `versions/<version>/tree`.

`GH_CONFIG_DIR` points at `config/gh`. The private home and XDG directories hold configuration, extensions, state, downloads and caches. The launcher disables telemetry and update notifications. Existing settings under `~/.config/gh` and Windows AppData are hidden by default. Environment tokens still work.

[Interactive login](https://cli.github.com/manual/gh_auth_login) can store a token in the system keychain or fall back to a file. **Before deleting the environment**, check `gh auth status`. If appropriate, log out with `gh auth logout --hostname github.com --user USER`. This can affect other installations using that account. Review OAuth grants separately. The cleaner leaves the keychain, Git and SSH configuration outside the environment, clones, requested downloads and external changes by extensions alone.

A login may leave system credentials on macOS, Windows or Linux. The report reminds you to check them. It cannot measure credential stores or infer which clones or downloads belong to this environment.

**Before deleting the environment**, stop running tools and run `venv-gh clean`. The offline preview shows the logical size of what it would remove and keep. Review external items manually. Adding `--apply` deletes only the selected items. The older `venv-gh-clean` entry point accepts the same flags.

| Scope | Preview | Delete |
|---|---|---|
| Caches and temporary files | `venv-gh clean` | `venv-gh clean --apply` |
| All managed versions, settings and data | `venv-gh clean --all` | `venv-gh clean --all --apply` |

Full cleanup erases local inventories. Uninstalling the wheel alone leaves private state behind. For a disposable installation, use `uv --no-cache --no-python-downloads pip install` or `python -m pip install --no-cache-dir` with the same package arguments. See [cleanup and limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md).

## Reproduce the manager offline

To verify the Python wheel before installation, use a trusted copy of [Venv Recipes](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#verify-a-manager) from the matching release commit, its README and an independently approved manifest digest.

```sh
venv-recipes verify-manager venv_gh-0.4.1-py3-none-any.whl --manifest-sha256 2cb8d12eb36a3482e36c302d363197dfa97cbf865d875c6a8c30354bae4783d6 --readme recipes/gh/README.md
```

## TestPyPI preview

Check that this version is available on [TestPyPI](https://test.pypi.org/project/venv-gh/). In a fresh environment, install dependencies from PyPI first and fetch only the manager from TestPyPI.

```bash
uv venv .venv
source .venv/bin/activate
uv --no-config pip install --only-binary=:all: ansi-footer==0.9.0
uv --no-config pip install --default-index https://test.pypi.org/simple/ --only-binary=:all: --no-deps venv-gh==0.4.1
gh --version
```
