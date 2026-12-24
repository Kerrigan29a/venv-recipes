# Go · venv-go

This unofficial Python package manages [Go releases](https://go.dev/dl/) in a virtual environment. The wheel contains the manager and launchers. **The first tool invocation downloads the complete Go toolchain, including `go`, `gofmt`, the standard library and build tools** for the current host. It selects the latest stable version unless you choose one first. The environment keeps that selection until you change it.

## Install

Use Python 3.9 or newer. The package version identifies the manager, independently of upstream releases. For a [TestPyPI preview](https://test.pypi.org/project/venv-go/), check that the manager version is available, install dependencies from PyPI first and keep the two indexes separate.

```sh
uv venv .venv
source .venv/bin/activate
uv --no-config pip install --only-binary=:all: ansi-footer==0.8.0
uv --no-config pip install --default-index https://test.pypi.org/simple/ --only-binary=:all: --no-deps venv-go==0.3.0
go version
```

On Windows, activate with `.\.venv\Scripts\Activate.ps1` in PowerShell. Once the same release is available on PyPI, use `uv pip install --only-binary=:all: venv-go==0.3.0` in a fresh environment.

Installing by name trusts the manager and its dependencies. For [installation by hash](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#install-from-an-approved-lock), obtain [requirements.txt](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/go/requirements.txt) from a reviewed commit matching this release before running any package code.

On first installation, `Check SHA-256` verifies the archive before extraction. `Check files` then reads the installed files and compares them with the inventory. A resumed download counts saved bytes in the percentage and only new bytes in the speed.

Progress uses `ansi-footer` on interactive standard error. Set `VENV_RECIPES_PROGRESS` to `auto` (default), `dark`, `light`, `ascii`, `plain` for a text counter or `off` for silence. Set `NO_COLOR=1` to keep Unicode without color. Redirecting standard error disables the display.

## Manage versions

```sh
venv-go list
venv-go list --all
venv-go info 1.27.5
venv-go use 1.27.5
venv-go current
venv-go check
venv-go list --installed
venv-go use stable
```

`list` shows stable versions and `--all` includes previews. `info` prints the hash and download URL without installing the tool. `use` verifies the download before changing the active version. A failed upgrade leaves the previous selection active. Switch to an installed version offline with `use VERSION`. Preview removal of an inactive version with `remove VERSION` and add `--apply` to delete it.

## Verify the download

The manager takes the highest numeric release marked stable in the [official Go catalog](https://go.dev/dl/?mode=json&include=all). Release candidates and betas require an explicit choice. Use versions without the leading `go`. The archive must have the expected filename for this release and host. Its SHA-256 must match the published value or, for an older file without one, a digest you approve independently.

Go publishes the catalog and the downloads. If both were compromised, a matching hash could still authorize a malicious SDK. Keep an independently approved hash or lock for repeatable builds.

The manager checks the complete archive before extraction. It verifies the requested executable on each launch. `venv-go check` verifies all installed files for the active version. Set `VENV_RECIPES_VERIFY_SDK=1` for a full check on every launch.

For a stronger first install, use `venv-go use 1.27.5 --sha256 "$APPROVED_SHA256"` or a trusted [platform-specific lock](https://github.com/Kerrigan29a/venv-recipes/tree/main/recipes/go/locks/1.27.5/). Review the lock independently, save it outside the environment as `tool.lock.json` and run these commands before launching the tool.

```sh
venv-go use --lock tool.lock.json
venv-go check --lock tool.lock.json
```

Add `--archive PATH` to the first command for an offline install. `venv-go lock` verifies an existing installation and prints its lock. This records what you observed. See [independent verification](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md#verify-the-sdk) to derive a lock from a trusted archive.

To reconstruct the manager itself before installation, use a trusted generator and matching README with the downloaded wheel.

```sh
venv-recipes verify-manager venv_go-0.3.0-py3-none-any.whl --manifest-sha256 7a025a1100840c477a5f33dc317d135de891ce48e23b6984e60c1d7c72c93643 --readme recipes/go/README.md
```

## Platforms and downloads

Targets include macOS 13+ on Intel and Apple silicon, Windows on x86, x86-64 and ARM64, and Linux on x86, x86-64, ARMv6, ARM64, ppc64, ppc64le, RISC-V 64, s390x and LoongArch64. See the [Go platform requirements](https://go.dev/wiki/MinimumRequirements). Cgo also needs suitable system libraries and a compiler.

The manager selects from 14 host targets. The [generator](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/recipes.md#upstream-archives) can fetch additional builds listed in the [catalog](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/README.md).

At 1.27.5, the macOS and Linux x86-64 and ARM64 archives and the Windows x86-64 archive were about 64–76 MiB. Allow additional space for extraction and installed versions. Retry an interrupted download with the same command. The manager keeps partial files under `cache/downloads` by SHA-256, requests missing bytes when supported and checks the whole file again. Set `VENV_RECIPES_OFFLINE=1` to disable network access by the manager. The native tool can still use the network.

## Storage and cleanup

Paths below are relative to `<venv>/var/venv-recipes/venv-go/`. Each release has its own `versions/<version>/tree`. Set `VENV_RECIPES_USE_SYSTEM=1` for one invocation with ordinary storage settings.

Inspect the active settings with `go env GOROOT GOTOOLCHAIN GOPATH GOMODCACHE GOCACHE GOENV GOTMPDIR GOTELEMETRYDIR`. The launcher sets `GOROOT` to the selected installation and [`GOTOOLCHAIN=local`](https://go.dev/doc/toolchain). A project cannot silently download and select a different Go toolchain. Select one explicitly if a project needs a newer version.

The launcher clears inherited `GOBIN` so installed tools normally use `data/go/bin` under the private `GOPATH`. Modules use `cache/mod`, builds use `cache/build`, temporary files use `tmp` and saved settings use `config/env`. The launcher directs [local telemetry](https://go.dev/doc/telemetry) to `state/telemetry` via Go's internal `TEST_TELEMETRY_DIR` setting. The [ordinary defaults](https://pkg.go.dev/cmd/go#hdr-Environment_variables) include `~/go`, the OS build cache and the user configuration directory. System mode still enforces the selected toolchain.

Module downloads, C compilers, tests and programs you run have their own trust and storage behavior. The cleaner leaves project files such as `go.mod`, `go.sum`, `go.work.sum`, vendored code, explicit outputs and test data alone. Back up tools you want to keep before removing all state.

Stop all installations and running tools first. Use `venv-go-clean` to preview cache and temporary paths and `venv-go-clean --apply` to clear them. Use `venv-go-clean --all --apply` only to delete all private versions, configuration and data for this tool. See [cleanup and limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md).
