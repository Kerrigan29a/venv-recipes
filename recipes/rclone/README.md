# rclone · rclone-binary

Unofficial redistribution of rclone 1.76.1. A normal pip or uv installation skips upstream verification.

The [official GitHub release](https://github.com/rclone/rclone/releases/tag/v1.76.1) provides 29 ZIPs and OpenPGP-signed SHA256SUMS also available at the [versioned download site](https://downloads.rclone.org/v1.76.1/). The wheel includes the MIT license section from README.txt. Both Mac binaries declare macOS 26. The provisional Intel minimum reflects a successful test on macOS 15.7.4. Validate your own target before distribution.

The fixed wheels cover macOS on x86-64 and ARM64, Windows on x86, x86-64 and ARM64, and Linux on x86, x86-64, ARMv5, ARMv6, ARMv7 and ARM64.

The other 18 archives cover AIX, FreeBSD, NetBSD, OpenBSD, Solaris, Plan 9 and Linux MIPS in both byte orders. Use `python -m venv_recipes targets recipes/rclone` to list selectors. The [archive guide](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/recipes.md#upstream-archives) explains how to fetch a verified download or build a local wheel on a matching host.

**Local builds only.** This project has retired the previous index distribution and released its name. Do not install this package by name from an index. Use a reviewed checkout and an explicit wheel path.

## Build and verify before installing

Use a reviewed copy of [Venv Recipes](https://github.com/Kerrigan29a/venv-recipes/blob/main/README.md) with Python 3.11 or newer. Run from the repository root with a fresh output directory. This example targets macOS Intel. See the [recipe](https://github.com/Kerrigan29a/venv-recipes/blob/main/recipes/rclone/recipe.py) for all archive names, pins and platform tags.

```bash
python3.14 -m venv_recipes build recipes/rclone --platform macosx_15_0_x86_64 --out-dir dist/new
wheel=dist/new/rclone_binary-1.76.1.post4-py3-none-macosx_15_0_x86_64.whl
```

Add `--from-dir inputs` to reuse local originals with their exact filenames. For the [optional verification](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/security.md), obtain the original archive independently and put it in `inputs/`. Follow [rclone’s release signing instructions](https://rclone.org/release_signing/) to authenticate SHA256SUMS with OpenPGP, then locate the exact ZIP name. The expected full fingerprint at review was `FBF737ECE9F8AB18604BD2AC93935E02FF3B54FA`. The verifier's checksum option does not perform this signature check.

The runtime digest below covers the distribution name, launcher settings and any plugin source. Get it from an independently reviewed copy of this recipe before trusting a downloaded wheel.

```bash
python3.14 -m venv_recipes verify "$wheel" \
  --archive inputs/rclone-v1.76.1-osx-amd64.zip \
  --runtime-sha256 cf2319fd7cb14c7931b6bf244f59af61180fb645357a0cf5cbde833fa7685c22 \
  --readme recipes/rclone/README.md \
  --binary rclone-v1.76.1-osx-amd64/rclone --sha256 e87e6578a46f1f4fc6c47f06cc998b738c6ef4499ead8409f1a85fef63386213 \
  --requirements dist/new/rclone-verified.txt

uv --offline --no-cache --no-python-downloads venv --python python3.14 .venv-rclone
uv --offline --no-cache pip install --python .venv-rclone/bin/python \
  --no-index --no-deps --require-hashes -r dist/new/rclone-verified.txt
.venv-rclone/bin/rclone version
```

## Storage and cleanup

Install in a virtual environment and run `rclone config paths`. The launcher uses `var/venv-recipes/rclone-binary/` inside the environment. The remotes file is `config/rclone.conf`, the cache is `cache/rclone` and temporary files use `tmp`. Existing remotes are hidden by default. Configuration can contain credentials. Back it up securely before deleting it.

The [ordinary locations](https://rclone.org/docs/#config-config-file) include a file beside the executable, `~/.config/rclone/rclone.conf`, legacy `~/.rclone.conf` or Windows AppData. Cache defaults include `~/.cache/rclone`, `~/Library/Caches/rclone` and Windows LocalAppData. Flags such as `--config`, `--cache-dir`, `--temp-dir`, `--workdir` and `--log-file` can write elsewhere. Set `VENV_RECIPES_USE_SYSTEM=1` for ordinary settings.

**Unmount and finish pending transfers before cleanup.** A VFS cache may contain unsent data. Removing bisync state can require a resync. The cleaner leaves local destinations, remote files, logs requested by path and provider grants untouched. Use absolute paths for data. The child process has a private home.

Stop the tool first. Use `rclone-binary-clean` to preview cache and temporary paths. Add `--apply` to delete them. Use `--all --apply` only if you intend to delete the entire private configuration, credentials, data and inventories for this package. See [cleanup and limits](https://github.com/Kerrigan29a/venv-recipes/blob/main/docs/storage.md).
