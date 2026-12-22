# Gum · gum-binary

Unofficial redistribution of Gum 2.0.2. A normal pip or uv installation skips upstream verification.

The [official release](https://github.com/charmbracelet/gum/releases/tag/v2.0.2) includes a checksum list and a Sigstore bundle. The recipe pins both. Digest checks alone do not authenticate the signing identity.

The nine wheels cover macOS on x86-64 and ARM64, Linux on x86, x86-64, ARMv6, ARMv7 and ARM64, and Windows on x86 and x86-64.

The other 15 archives cover FreeBSD, NetBSD and OpenBSD on x86, x86-64, ARMv6, ARMv7 and ARM64. Use `python -m wheel_recipes targets recipes/gum` to list selectors. The [archive guide](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/recipes.md#upstream-archives) explains how to fetch a verified download or build a local wheel on a matching host.

## Install from PyPI

In an active virtual environment, run `uv pip install gum-binary==2.0.2.post4` or `python -m pip install gum-binary==2.0.2.post4`.

## Build and verify before installing

Use a reviewed copy of [Wheel Recipes](https://github.com/Kerrigan29a/wheel-recipes/blob/main/README.md) with Python 3.11 or newer. Run from the repository root with a fresh output directory. This example targets macOS Intel. See the [recipe](https://github.com/Kerrigan29a/wheel-recipes/blob/main/recipes/gum/recipe.py) for all archive names, pins and platform tags.

```bash
python3.14 -m wheel_recipes build recipes/gum --platform macosx_13_0_x86_64 --out-dir dist/new
wheel=dist/new/gum_binary-2.0.2.post4-py3-none-macosx_13_0_x86_64.whl
```

Add `--from-dir inputs` to reuse local originals with their exact filenames. For the [optional verification](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/security.md), obtain the original archive independently and put it in `inputs/`. Get the tarball and authenticated checksum list from the original release. To check the included signature with Cosign instead, replace the `--checksums` option and its argument with `--identity 'https://github.com/charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main' --release charmbracelet/gum@v2.0.2`. Check the expected signer independently. Use `--trusted-root PATH` for offline verification.

The runtime digest below covers the distribution name, launcher settings and any plugin source. Get it from an independently reviewed copy of this recipe before trusting a downloaded wheel.

```bash
python3.14 -m wheel_recipes verify "$wheel" \
  --archive inputs/gum_2.0.2_Darwin_x86_64.tar.gz \
  --runtime-sha256 7a2c8b39958e35039c2fddf9218614a33d8d217ac80d82186aa5213bcfee5f90 \
  --readme recipes/gum/README.md \
  --binary gum_2.0.2_Darwin_x86_64/gum --checksums inputs/checksums.txt \
  --requirements dist/new/gum-verified.txt

uv --offline --no-cache --no-python-downloads venv --python python3.14 .venv-gum
uv --offline --no-cache pip install --python .venv-gum/bin/python \
  --no-index --no-deps --require-hashes -r dist/new/gum-verified.txt
.venv-gum/bin/gum --version
```

## Storage and cleanup

Install in a virtual environment and run `gum --version`. The launcher gives Gum a private home, configuration, cache and temporary directory under `var/wheel-recipes/gum-binary/`. The [external editor in gum write](https://github.com/charmbracelet/gum/blob/v2.0.2/write/write.go) creates `gum.*.md` using the system temporary directory by default. Here those drafts go into `tmp`. Treat them as potentially sensitive.

The inspected version did not show a persistent default Gum history or configuration file. [gum log --file](https://github.com/charmbracelet/gum/blob/v2.0.2/log/command.go), shell redirections, editors and commands invoked by `gum spin` can write elsewhere. The cleaner leaves those external outputs alone. Set `WHEEL_RECIPES_USE_SYSTEM=1` for ordinary paths.

Stop the tool first. Use `gum-binary-clean` to preview cache and temporary paths. Add `--apply` to delete them. Use `--all --apply` only if you intend to delete the entire private configuration, credentials, data and inventories for this package. See [cleanup and limits](https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/storage.md).
