# Lean 4 and Lake · lean4-toolchain

Unofficial redistribution of Lean 4 and Lake 4.37.1 for macOS and Linux on x86-64 and ARM64, and Windows on x86-64. A normal pip or uv installation skips upstream verification.

The [Lean release](https://github.com/leanprover/lean4/releases/tag/v4.37.1) includes lean, lake, leanc, leanchecker and leanmake. The launcher uses the packaged SDK regardless of the project’s lean-toolchain file. Confirm compatibility first. The SDK wheels are about 1 GB, well above the default PyPI upload limit. This recipe is local only. Allow several GB of temporary storage for building, verification and installation. The macOS minimum is provisional.

On Windows the SDK exposes `lean`, `lake`, `leanc` and `leanchecker` as console commands. Use `--platform win_amd64`, the official `lean-4.37.1-windows.tar.zst` and `--sdk lean,lake,leanc,leanchecker` for verification. The upstream `leanmake` shell script stays inside the SDK. It requires a Unix shell.

## Build and install

Use a reviewed copy of [Wheel Recipes](https://github.com/Kerrigan29a/wheel-recipes/blob/main/README.md) with Python 3.11 or newer. Run from the repository root with a fresh output directory. This example targets macOS Intel. See the [recipe](https://github.com/Kerrigan29a/wheel-recipes/blob/main/recipes/lean/recipe.py) for all archive names, pins and platform tags.

```bash
python3.14 -m wheel_recipes build recipes/lean --platform macosx_13_0_x86_64 --out-dir dist/new
wheel=dist/new/lean4_toolchain-4.37.1.post4-py3-none-macosx_13_0_x86_64.whl
```

Add `--from-dir inputs` to reuse local originals with their exact filenames. For the [optional verification](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/security.md), obtain the original archive independently and put it in `inputs/`. Compare the tar.zst digest with the corresponding asset in the [upstream release data](https://api.github.com/repos/leanprover/lean4/releases/tags/v4.37.1). On Python 3.11–3.13 install the generator with its zstd extra. Python 3.14 and newer use the standard library decoder where available.

The runtime digest below covers the distribution name, launcher settings and any plugin source. Get it from an independently reviewed copy of this recipe before trusting a downloaded wheel. Review [plugin.py](https://github.com/Kerrigan29a/wheel-recipes/blob/main/recipes/lean/plugin.py) as well. It runs with your permissions when you invoke the installed tool or its cleaner.

```bash
python3.14 -m wheel_recipes verify "$wheel" \
  --archive inputs/lean-4.37.1-darwin.tar.zst \
  --runtime-sha256 66334589c3874443bcf9e951445e0f8bdc8280885cc7ad40f11c58d73d8ef5b3 \
  --readme recipes/lean/README.md \
  --sdk lean,lake,leanc,leanchecker,leanmake --sha256 ec5de78c1ee5749b68de230e7181211d99ab79517b674d63f05ddeee94682b27 \
  --requirements dist/new/lean-verified.txt

uv --offline --no-cache --no-python-downloads venv --python python3.14 .venv-lean
uv --offline --no-cache pip install --python .venv-lean/bin/python \
  --no-index --no-deps --require-hashes -r dist/new/lean-verified.txt
.venv-lean/bin/lean --version
```

## Storage and cleanup

Install in a virtual environment and run `lean --version` and `lake --version`. The SDK includes Lake and runs without Elan. The launcher redirects the [Lake configuration and artifact cache](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Lake/), Mathlib cache and Elan home to `config/lake.toml`, `cache/lake`, `cache/mathlib` and `data/elan` under `var/wheel-recipes/lean4-toolchain/`. Ordinary paths include `~/.lake/config.toml`, `~/.cache/lake`, `~/.cache/mathlib` and `~/.elan`. Set `WHEEL_RECIPES_USE_SYSTEM=1` to use ordinary storage without recording outputs.

**Before removing the environment**, run `lean4-toolchain-clean --project .` in the same project directory used for `lake`. Add `--apply` to delete listed files created under `.lake/build` and `.lake/config` that still match the recorded file identity, size and timestamps. Stop concurrent builds first. New directories are removed only if empty. Pre-existing or changed files, existing directories, dependency checkouts in `.lake/packages`, manifests, custom output paths and outputs of user code stay in place. The inventory is local to this environment.

Stop the tool first. Use `lean4-toolchain-clean` to preview cache and temporary paths. Add `--apply` to delete them. Use `--all --apply` only if you intend to delete the entire private configuration, credentials, data and inventories for this package. See [cleanup and limits](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/storage.md).
