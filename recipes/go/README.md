# Go · venv-go

This unofficial Python package manages [Go releases](https://go.dev/dl/) in a virtual environment. The `venv-go` wheel contains the manager and launchers. **By default, the first call to either `go` or `gofmt` downloads the Go toolchain.**

## Install from PyPI

Use Python 3.9 or later. The version in the install command identifies the manager. You can choose the Go version separately.

```bash
uv venv .venv
source .venv/bin/activate
uv pip install --only-binary=:all: venv-go==0.4.1
go version
```

On Windows, replace `source .venv/bin/activate` with `.\.venv\Scripts\Activate.ps1` in PowerShell. If this release is only available on TestPyPI, follow the preview instructions below.

Installing by name trusts the manager and its dependencies. For [installation by hash](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#install-from-an-approved-lock), obtain [requirements.txt](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/go/requirements.txt) from a reviewed commit matching this release before running any package code.

## First run

When you run `go version` in a fresh environment, the manager handles the installation automatically.

1. Finds the latest stable Go release in the official Go download catalog.
2. Downloads the official archive for your operating system and CPU architecture.
3. Checks the SHA-256 of the archive against the value in the Go catalog.
4. Extracts the complete toolchain into the virtual environment, including `go`, `gofmt`, the standard library and build tools.
5. Reads the installed files back and compares them with the inventory recorded during extraction.
6. Activates that toolchain for this environment and runs `go version`.

Both `go` and `gofmt` reuse this toolchain. Each launch checks the requested executable. The manager can launch both commands offline and keeps the selected toolchain until you change it. Run `venv-go use stable` to update explicitly.

To choose a specific release from the start, run `venv-go use 1.27.5` after installing the manager and before `go version`.

If `Check SHA-256` or `Check files` fails, the manager stops before running the tool.

On an interactive terminal, `ansi-footer` shows progress on standard error. Redirecting standard error disables the display. Press Ctrl+C during a download to stop with exit status 130. The previous selection stays active. Repeat the command to resume when the server supports it.

## Use the version manager

Use `go` and `gofmt` for everyday work. Run `venv-go` with a subcommand to manage Go in the active virtual environment. For help, run `venv-go --help` or `venv-go use --help`.

| Command | What it does |
|---|---|
| `venv-go list` | List stable releases and flag missing archives or hashes for this platform. |
| `venv-go list --all` | Include prereleases. Use the exact version shown to select one. |
| `venv-go info` | Show the SHA-256 and URL for the latest stable archive without installing it. |
| `venv-go info 1.27.5` | Inspect a specific release before downloading it. |
| `venv-go list --installed` | List local versions offline. An asterisk marks the active version. |
| `venv-go current` | Print the active Go version offline. Reports an error if none is selected. |
| `venv-go use 1.27.5` | Install and select this version, or switch back to it offline if already installed. |
| `venv-go use stable` | Look up the latest stable release and select it after verification. |
| `venv-go check` | Verify every file in the active toolchain, including the standard library, against the local inventory. |
| `venv-go remove 1.27.5` | Preview the directory to delete. Only inactive versions can be removed. |
| `venv-go remove 1.27.5 --apply` | Delete that inactive version and keep the others. |

Several versions can coexist. `use` prints the selected version without running Go. If verification fails, the previous selection stays active. To switch back after an update, find the previous version with `venv-go list --installed` and select it with `venv-go use VERSION`.

## Verify and repeat an installation

Normal launches check the installation record and the requested executable. For a full scan, `venv-go check` chooses the number of hashing threads automatically (`--jobs auto`). Use `venv-go check --jobs 1` for a sequential scan or specify a count from 1 to 32.

| Command | When to use it |
|---|---|
| `venv-go lock > go.lock.json` | Verify the active installation and save its version, platform, URL and hashes as JSON. |
| `venv-go check --lock go.lock.json` | Check that the active version and all installed files match an approved lock. |
| `venv-go use --lock go.lock.json` | Reproduce that installation in another environment on the same platform. |
| `venv-go use --lock go.lock.json --archive "$ARCHIVE"` | Install offline using the lock and a local copy of the official archive. |

Write the lock to a new file outside the virtual environment. A locally generated lock records what you installed. For independent assurance before the first launch, [derive a lock from a verified archive](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#derive-an-sdk-lock-independently) or review a [reference lock for your platform](https://github.com/Kerrigan29a/venv-recipes/tree/main/recipes/go/locks/1.27.5/).

You can also pin just the archive. Set `APPROVED_SHA256` to an independently verified digest (64 lowercase hexadecimal digits). For offline use, set `ARCHIVE` to the local path of the official archive for your platform. Choose one command for a fresh environment.

| Command | What it checks |
|---|---|
| `venv-go use 1.27.5 --sha256 "$APPROVED_SHA256"` | Download the exact version and require your hash. A conflicting published hash stops installation. |
| `venv-go use 1.27.5 --archive "$ARCHIVE" --sha256 "$APPROVED_SHA256"` | Verify the local archive against your hash without contacting the release server. |

A lock already supplies the version and hash. Use `--lock` on its own or with `--archive`.

### How the manager verifies downloads

The manager takes the highest numeric release marked stable in the [official Go catalog](https://go.dev/dl/?mode=json&include=all). Release candidates and betas require an explicit choice. Use versions without the leading `go`. The archive must have the expected filename for this release and host. Its SHA-256 must match the published value or, for an older file without one, a digest you approve independently.

Go publishes the catalog and the downloads. If both were compromised, a matching hash could still authorize a malicious SDK. Keep an independently approved hash or lock for repeatable builds.

## Platforms and downloads

Targets include macOS 13+ on Intel and Apple silicon, Windows on x86, x86-64 and ARM64, and Linux on x86, x86-64, ARMv6, ARM64, ppc64, ppc64le, RISC-V 64, s390x and LoongArch64. See the [Go platform requirements](https://go.dev/wiki/MinimumRequirements). Cgo also needs suitable system libraries and a compiler.

The manager selects from 14 host targets. The [generator](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/recipes.md#upstream-archives) can fetch additional builds listed in the [catalog](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/README.md).

At 1.27.5, the macOS and Linux x86-64 and ARM64 archives and the Windows x86-64 archive were about 64–76 MiB. Allow additional space for extraction and installed versions. Retry an interrupted download with the same command. The progress percentage includes previously downloaded bytes. The speed counts only new bytes. The manager keeps partial files under `cache/downloads` by SHA-256, requests missing bytes when supported and checks the whole file again.

## Environment variables

| Setting | Effect |
|---|---|
| `VENV_RECIPES_PROGRESS=auto` | Use the default progress display. Choose `dark`, `light`, `ascii`, `plain` (text counter) or `off` (silent) to override it. |
| `NO_COLOR=1` | Keep Unicode symbols without color. |
| `VENV_RECIPES_OFFLINE=1` | Disable network access for the manager. Go can still use the network. |
| `VENV_RECIPES_VERIFY_SDK=1` | Check all installed files of the active version on every launch. |
| `VENV_RECIPES_USE_SYSTEM=1` | Use the usual Go settings and caches. The launcher still points `GOROOT` at the selected toolchain and sets `GOTOOLCHAIN=local`. |

## Storage and cleanup

Paths below are relative to `<venv>/var/venv-recipes/venv-go/`. Each release has its own `versions/<version>/tree`.

Inspect the active settings with `go env GOROOT GOTOOLCHAIN GOPATH GOMODCACHE GOCACHE GOENV GOTMPDIR GOTELEMETRYDIR`. The launcher sets `GOROOT` to the selected installation and [`GOTOOLCHAIN=local`](https://go.dev/doc/toolchain). A project cannot silently download and select a different Go toolchain. Select one explicitly if a project needs a newer version.

The launcher clears inherited `GOBIN` so installed tools normally use `data/go/bin` under the private `GOPATH`. Modules use `cache/mod`, builds use `cache/build`, temporary files use `tmp` and saved settings use `config/env`. The launcher directs [local telemetry](https://go.dev/doc/telemetry) to `state/telemetry` via Go's internal `TEST_TELEMETRY_DIR` setting. The [ordinary defaults](https://pkg.go.dev/cmd/go#hdr-Environment_variables) include `~/go`, the OS build cache and the user configuration directory. System mode still enforces the selected toolchain.

Module downloads, C compilers, tests and programs you run have their own trust and storage behavior. The cleaner leaves project files such as `go.mod`, `go.sum`, `go.work.sum`, vendored code, explicit outputs and test data alone. Back up tools you want to keep before removing all state.

For [module and workspace files](https://go.dev/ref/mod), the launcher checks the nearest `go.mod`, `go.sum`, `go.work` and `go.work.sum`. It also checks a file named by `go build -o FILE`. When a file appears or changes, the manager remembers its path and reports its current size. Default binary names, output directories, test artifacts and custom flags can escape observation.

**Before deleting the environment**, stop running tools and run `venv-go clean`. The offline preview shows the logical size of what it would remove and keep. Review external items manually. Adding `--apply` deletes only the selected items. The older `venv-go-clean` entry point accepts the same flags.

| Scope | Preview | Delete |
|---|---|---|
| Caches and temporary files | `venv-go clean` | `venv-go clean --apply` |
| All managed versions, settings and data | `venv-go clean --all` | `venv-go clean --all --apply` |

Full cleanup erases local inventories. Uninstalling the wheel alone leaves private state behind. For a disposable installation, use `uv --no-cache --no-python-downloads pip install` or `python -m pip install --no-cache-dir` with the same package arguments. See [cleanup and limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md).

## Reproduce the manager offline

To verify the Python wheel before installation, use a trusted copy of [Venv Recipes](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#verify-a-manager) from the matching release commit, its README and an independently approved manifest digest.

```sh
venv-recipes verify-manager venv_go-0.4.1-py3-none-any.whl --manifest-sha256 d040d6f04f97af895e7fe1baabcef68bbe0c2055550f573c6f99d7d67e77ad1b --readme recipes/go/README.md
```

## TestPyPI preview

Check that this version is available on [TestPyPI](https://test.pypi.org/project/venv-go/). In a fresh environment, install dependencies from PyPI first and fetch only the manager from TestPyPI.

```bash
uv venv .venv
source .venv/bin/activate
uv --no-config pip install --only-binary=:all: ansi-footer==0.8.0
uv --no-config pip install --default-index https://test.pypi.org/simple/ --only-binary=:all: --no-deps venv-go==0.4.1
go version
```
