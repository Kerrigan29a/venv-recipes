# Lean 4 and Lake · lean4-downloader

Unofficial Python launcher for [Lean 4.37.1](https://github.com/leanprover/lean4/releases/tag/v4.37.1). The small Python wheel contains the downloader and launchers. **First use downloads a 661–700 MB SDK** from the Lean project's GitHub release. Allow several GB of free space for the archive and extracted SDK together. On macOS Intel the installed SDK takes about 3.5 GB.

## Install in a virtual environment

```bash
uv venv --python 3.14 .venv
source .venv/bin/activate
uv pip install --only-binary=:all: lean4-downloader==4.37.1
lean --version
lake --version
```

On Windows activate with `.venv\Scripts\Activate.ps1` in PowerShell. You can also install with `python -m pip install --only-binary=:all: lean4-downloader==4.37.1`. A Python build with the standard library Zstandard decoder (3.14+) avoids an extra dependency. Python 3.9–3.13 use a pinned `backports.zstd` wheel. Prefer a [maintained Python version](https://devguide.python.org/versions/).

Installing by name trusts the Python package. To check the downloader **before** running its code, use a fresh environment and a [requirements file](https://github.com/Kerrigan29a/wheel-recipes/blob/main/recipes/lean/requirements.txt) from a reviewed Git commit matching this release. Save the approved file locally and use `uv pip install --only-binary=:all: --require-hashes -r requirements.txt` in place of the install command above.

## What runs

This package uses a fixed SDK without Elan. It ignores the project's `lean-toolchain` selection. Check compatibility before building. All supported hosts get `lean`, `lake`, `leanc` and `leanchecker`. The `leanmake` command requires Unix. The launcher selects the OS and CPU seen by Python.

| Host | Official archive | Size |
|---|---|---:|
| macOS 13+ Intel | `lean-4.37.1-darwin.tar.zst` | 700.3 MB |
| macOS 13+ Apple silicon | `lean-4.37.1-darwin_aarch64.tar.zst` | 690.2 MB |
| Linux x86-64 | `lean-4.37.1-linux.tar.zst` | 661.2 MB |
| Linux ARM64 | `lean-4.37.1-linux_aarch64.tar.zst` | 663.4 MB |
| Windows x86-64 | `lean-4.37.1-windows.tar.zst` | 688.2 MB |

The host list describes archive selection. The SDK still needs compatible system libraries. The macOS minimum is provisional. No SDK is downloaded during `pip` or `uv` installation.

## Check the SDK

```bash
lean4-downloader-fetch --info
lean4-downloader-fetch
lean4-downloader-fetch --check
```

The first command prints the selected archive's SHA-256 and URL without fetching it. Compare them with the `digest` and `browser_download_url` fields in the [official release data](https://api.github.com/repos/leanprover/lean4/releases/tags/v4.37.1). The second prepares the SDK without running Lean. You can skip it and let the first tool invocation prepare the SDK. To use an existing archive instead, run `lean4-downloader-fetch --archive PATH` before the first launch.

The downloader checks the whole archive against the [recipe's fixed hash](https://github.com/Kerrigan29a/wheel-recipes/blob/main/recipes/lean/recipe.py) before decompressing. It checks the resulting files against a second pinned digest before making them available. Subsequent launches verify the installation receipt and selected executable. The last command checks all installed files, including libraries. Set `WHEEL_RECIPES_VERIFY_SDK=1` to perform that full check at every launch. The checks depend on a trusted Python environment and downloader.

Set `WHEEL_RECIPES_OFFLINE=1` to forbid automatic downloads. Lake and project code can still access the network. Interactive progress goes to standard error. Use `WHEEL_RECIPES_PROGRESS=off` to hide it.

## Reproduce the downloader offline

Use a trusted copy of [Wheel Recipes](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/security.md#verify-a-downloader) from the matching release commit and a separately approved manifest digest. This example assumes that you have already downloaded the Python wheel. A digest copied from an untrusted package page cannot authenticate that package.

```bash
python3.14 -m wheel_recipes verify-downloader lean4_downloader-4.37.1-py3-none-any.whl \
  --manifest-sha256 cdc048e64ab7f3d755c7966c6b2c0f625630c07d1ca816ef7577f66eaf5b4990 \
  --readme recipes/lean/README.md --requirements verified.txt
```

The verifier reconstructs the complete wheel without importing the received package or [Lake plugin](https://github.com/Kerrigan29a/wheel-recipes/blob/main/recipes/lean/plugin.py). The manifest binds the version, archive URLs and hashes, installation receipts, redirects, launcher policy and plugin hash. You can also [build a bundled SDK wheel locally](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/recipes.md#build-locally).

## Storage and cleanup

The SDK stays under `<venv>/var/wheel-recipes/lean4-downloader/sdk/`. The archive is temporary. The launcher redirects [Lake configuration and caches](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Lake/), Mathlib cache and Elan home to `config/lake.toml`, `cache/lake`, `cache/mathlib` and `data/elan` under `<venv>/var/wheel-recipes/lean4-downloader/`. Ordinary paths include `~/.lake/config.toml`, `~/.cache/lake`, `~/.cache/mathlib` and `~/.elan`. Set `WHEEL_RECIPES_USE_SYSTEM=1` to use ordinary settings without tracking project outputs. The SDK still lives in the virtual environment.

Stop running tools before cleanup. Each command previews changes. Add `--apply` to remove the listed files.

- Run `lean4-downloader-clean --project .` **first**, in the directory used for `lake`. It identifies recorded, unchanged outputs under `.lake/build` and `.lake/config`. Existing or edited files, dependency checkouts in `.lake/packages`, manifests, custom output paths and user code outputs can remain. New directories are removed only if empty.
- Run `lean4-downloader-clean` for caches and temporary files.
- Run `lean4-downloader-clean --all` to preview removal of every downloaded SDK, private configuration, credentials and inventories. Use `lean4-downloader-clean --all --apply` before uninstalling the wheel if you want to delete that state. Removing the entire virtual environment also removes it. Uninstalling the Python package alone leaves the SDK behind.

See [storage and cleanup limits](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/storage.md). A virtual environment does not sandbox Lean, Lake or project code.
