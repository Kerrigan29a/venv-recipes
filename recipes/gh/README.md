# GitHub CLI · gh-binary

Unofficial redistribution of GitHub CLI 2.108.0. A normal pip or uv installation skips upstream verification.

The [official release](https://github.com/cli/cli/releases/tag/v2.108.0) provides ZIP and tar.gz archives. The recipe pins the upstream checksum list.

The nine wheels cover macOS on x86-64 and ARM64, Linux on x86, x86-64, ARMv6 and ARM64, and Windows on x86, x86-64 and ARM64. The Windows ZIPs use the path `bin/gh.exe` without an enclosing directory.

**Local builds only.** This project has retired the previous index distribution and released its name. Do not install this package by name from an index. Use a reviewed checkout and an explicit wheel path.

## Build and verify before installing

Use a reviewed copy of [Venv Recipes](https://github.com/Kerrigan29a/venv-recipes/blob/main/README.md) with Python 3.11 or newer. Run from the repository root with a fresh output directory. This example targets macOS Intel. See the [recipe](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/gh/recipe.py) for all archive names, pins and platform tags.

```bash
python3.14 -m venv_recipes build recipes/gh --platform macosx_13_0_x86_64 --out-dir dist/new
wheel=dist/new/gh_binary-2.108.0.post4-py3-none-macosx_13_0_x86_64.whl
```

Add `--from-dir inputs` to reuse local originals with their exact filenames. For the [optional verification](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md), obtain the original archive independently and put it in `inputs/`. Download the matching ZIP and checksum file from GitHub. Authenticate the checksum list independently.

The runtime digest below covers the distribution name, launcher settings and any plugin source. Get it from an independently reviewed copy of this recipe before trusting a downloaded wheel.

```bash
python3.14 -m venv_recipes verify "$wheel" \
  --archive inputs/gh_2.108.0_macOS_amd64.zip \
  --runtime-sha256 99f22ae06b3db65746a2669a75e2f724df6e548c862dea33b5788a17f58d2764 \
  --readme recipes/gh/README.md \
  --binary gh_2.108.0_macOS_amd64/bin/gh --checksums inputs/gh_2.108.0_checksums.txt \
  --requirements dist/new/gh-verified.txt

uv --offline --no-cache --no-python-downloads venv --python python3.14 .venv-gh
uv --offline --no-cache pip install --python .venv-gh/bin/python \
  --no-index --no-deps --require-hashes -r dist/new/gh-verified.txt
.venv-gh/bin/gh --version
```

## Storage and cleanup

Install in a virtual environment and run `gh --version`. The launcher puts GitHub CLI settings and hosts in `var/venv-recipes/gh-binary/config/gh` under that environment. State and extensions use `state/gh`, downloads use `data/gh` and cached responses use `cache/gh` under the same root. The launcher disables telemetry and update checks.

The [upstream defaults](https://github.com/cli/go-gh/blob/v2.17.1/pkg/config/config.go) include `~/.config/gh`, `~/.local/state/gh`, `~/.local/share/gh`, `~/.cache/gh` and the Windows AppData directories. A private home hides existing settings. For a single invocation with ordinary settings, set `VENV_RECIPES_USE_SYSTEM=1`.

**Before deleting the environment**, check `gh auth status`. [Interactive login](https://cli.github.com/manual/gh_auth_login) can store a token in the system keychain or fall back to a file. Log out of the intended account with `gh auth logout --hostname github.com --user USER` if appropriate. Logout can affect other installations using the same account. Review OAuth grants separately. The cleaner leaves the keychain, Git and SSH configuration outside the environment, extensions' external writes, clones and downloads alone. Environment tokens still work.

Stop the tool first. Use `gh-binary-clean` to preview cache and temporary paths. Add `--apply` to delete them. Use `--all --apply` only if you intend to delete the entire private configuration, credentials, data and inventories for this package. See [cleanup and limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md).
