# Go · go-toolchain

Unofficial redistribution of Go 1.27.5. A normal pip or uv installation skips upstream verification.

The [Go distribution](https://go.dev/dl/#go1.27.5) includes go, gofmt, the standard library and build tools. Check the [minimum OS requirements](https://go.dev/wiki/MinimumRequirements).

The recipe covers all 39 toolchain archives. The fixed wheels cover macOS on x86-64 and ARM64, Windows on x86, x86-64 and ARM64, and Linux on x86, x86-64, ARMv6, ARM64, ppc64, ppc64le, RISC-V 64, s390x and LoongArch64. The LoongArch64 wheel is local only. The Linux launchers and compiler tools are statically linked. Cgo still needs suitable system libraries and a C compiler.

The 25 additional downloads cover AIX, DragonFly BSD, FreeBSD, NetBSD, OpenBSD, illumos, Solaris, Plan 9 and Linux MIPS in both byte orders. Use `python -m wheel_recipes targets recipes/go` to list selectors. The [archive guide](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/recipes.md#upstream-archives) explains how to fetch a verified download or build a local wheel on a matching host.

## Install from PyPI

In an active virtual environment, run `uv pip install go-toolchain==1.27.5.post4` or `python -m pip install go-toolchain==1.27.5.post4`.

## Build and verify before installing

Use a reviewed copy of [Wheel Recipes](https://github.com/Kerrigan29a/wheel-recipes/blob/main/README.md) with Python 3.11 or newer. Run from the repository root with a fresh output directory. This example targets macOS Intel. See the [recipe](https://github.com/Kerrigan29a/wheel-recipes/blob/main/recipes/go/recipe.py) for all archive names, pins and platform tags.

```bash
python3.14 -m wheel_recipes build recipes/go --platform macosx_13_0_x86_64 --out-dir dist/new
wheel=dist/new/go_toolchain-1.27.5.post4-py3-none-macosx_13_0_x86_64.whl
```

Add `--from-dir inputs` to reuse local originals with their exact filenames. For the [optional verification](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/security.md), obtain the original archive independently and put it in `inputs/`. Check the tar.gz digest against the [Go download catalog](https://go.dev/dl/?mode=json&include=all).

The runtime digest below covers the distribution name, launcher settings and any plugin source. Get it from an independently reviewed copy of this recipe before trusting a downloaded wheel.

```bash
python3.14 -m wheel_recipes verify "$wheel" \
  --archive inputs/go1.27.5.darwin-amd64.tar.gz \
  --runtime-sha256 a8fb93900d403e41d38fafdb57be61430c7afc5b863dfb861facdcf5605b7e63 \
  --readme recipes/go/README.md \
  --sdk go,gofmt --sha256 830cfc7aa9cac957f03908131bee2a0e0e5d5b22f1596e2b5dcdd8740e1ee597 \
  --requirements dist/new/go-verified.txt

uv --offline --no-cache --no-python-downloads venv --python python3.14 .venv-go
uv --offline --no-cache pip install --python .venv-go/bin/python \
  --no-index --no-deps --require-hashes -r dist/new/go-verified.txt
.venv-go/bin/go version
```

## Storage and cleanup

Install in a virtual environment and run `go env GOROOT GOPATH GOMODCACHE GOCACHE GOENV GOTMPDIR GOTELEMETRYDIR`. The packaged Go SDK and gofmt use `GOTOOLCHAIN=local`. Under `var/wheel-recipes/go-toolchain/`, installed programs use `data/go/bin` by default, downloads use `cache/mod`, builds use `cache/build`, temporary files use `tmp` and saved settings use `config/env`. Local telemetry uses `state/telemetry` via Go's internal `TEST_TELEMETRY_DIR` setting.

[Ordinary Go defaults](https://pkg.go.dev/cmd/go#hdr-Environment_variables) include `~/go`, the OS cache directory under `go-build`, and the user configuration directory under `go` for settings and [telemetry](https://go.dev/doc/telemetry). Set `WHEEL_RECIPES_USE_SYSTEM=1` for ordinary storage. The packaged toolchain stays selected.

Project files such as `go.mod`, `go.sum`, `go.work.sum`, vendored packages, explicit outputs, test data and files written by programs you run can remain outside the environment. The cleaner keeps those files. Back up any installed tools you want to keep before removing all state.

Stop the tool first. Use `go-toolchain-clean` to preview cache and temporary paths. Add `--apply` to delete them. Use `--all --apply` only if you intend to delete the entire private configuration, credentials, data and inventories for this package. See [cleanup and limits](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/storage.md).
