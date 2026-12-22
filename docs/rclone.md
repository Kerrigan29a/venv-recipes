# rclone

The [recipe](../recipes/rclone.py) packages [rclone 1.76.1](https://downloads.rclone.org/v1.76.1/) as `local-rclone`. The [launcher](storage.md) runs the original `rclone` or `rclone.exe` from the environment. The ZIP includes the [MIT license](https://rclone.org/licence/) in `README.txt`. Wheel Recipes 0.5.0 extracts that section and includes the original signed `SHA256SUMS` in the wheel.

> **Unofficial redistribution.** A normal pip or uv install skips the comparison with the official ZIP. [Optional verification](#optional-verification) is available before installation.

## Install the local Intel Mac sample

Run from the project root with a fresh environment. [Build a wheel](#build-a-wheel) first. For installation by hash [verify the wheel](#optional-verification) and substitute `-r dist/new/rclone-verified.txt` for its path.

```bash
uv --offline --no-cache --no-python-downloads venv --python "$(command -v python3)" .venv-rclone
uv --offline --no-cache pip install --python .venv-rclone/bin/python \
  --no-index --no-deps --only-binary :all: --require-hashes dist/new/local_rclone-1.76.1.post1-py3-none-macosx_15_0_x86_64.whl
.venv-rclone/bin/rclone version
```

Run `.venv-rclone/bin/rclone config paths` to see the private configuration, cache and temporary directory. Review [rclone state](../wheel_recipes/readmes/rclone.md) before deleting settings. Older local wheels without `.post1` run the native command with ordinary storage. Avoid `selfupdate` to keep installed bytes pinned.

## Build a wheel

Use the project root and Python 3.11 or newer. Choose a fresh output directory and one of these targets, or replace `--platform TAG` with `--all`.

| Wheel target | Official ZIP suffix |
|---|---|
| `macosx_15_0_x86_64` | `osx-amd64` |
| `macosx_26_0_arm64` | `osx-arm64` |
| `manylinux_2_17_x86_64` | `linux-amd64` |
| `manylinux_2_17_aarch64` | `linux-arm64` |
| `win_amd64` | `windows-amd64` |
| `win_arm64` | `windows-arm64` |

Both macOS executables declare a deployment target of 26.0. The Intel tag reflects a local test on macOS 15.7.4. Treat it as provisional. Validate compatibility on the minimum advertised systems before publication.

```bash
python3 -B -m wheel_recipes build recipes/rclone.py \
  --platform macosx_15_0_x86_64 --out-dir dist/new
```

The recipe fetches the [official GitHub release](https://github.com/rclone/rclone/releases/tag/v1.76.1). Its six ZIP files and signed checksum list match the versioned download site. For offline builds, pass `--from-dir DIR` with the original `SHA256SUMS` and matching ZIP files. The builder checks the pinned digest of the complete checksum list before using its entries.

## Optional verification

Use a trusted installation of Wheel Recipes 0.5.0 or later. Obtain the original ZIP and `SHA256SUMS` from the [versioned release](https://downloads.rclone.org/v1.76.1/). Follow [rclone's release signing instructions](https://rclone.org/release_signing/) to authenticate the signing key and verify the OpenPGP signature. The expected full fingerprint for this release is `FBF737ECE9F8AB18604BD2AC93935E02FF3B54FA`. Check the digest for the exact ZIP filename in the authenticated message. The CLI's `--checksums` option alone does not validate OpenPGP signatures.

For the Intel Mac, confirm the ZIP digest below independently, then run this example with the archive under `inputs/` and the wheel in `dist/new/`.

```bash
wheel-recipes verify dist/new/local_rclone-1.76.1-py3-none-macosx_15_0_x86_64.whl \
  --archive inputs/rclone-v1.76.1-osx-amd64.zip \
  --binary rclone-v1.76.1-osx-amd64/rclone \
  --sha256 e87e6578a46f1f4fc6c47f06cc998b738c6ef4499ead8409f1a85fef63386213 \
  --requirements dist/new/rclone-verified.txt
```

Use the [installation command](#install-the-local-intel-mac-sample) with `-r dist/new/rclone-verified.txt` to install this exact wheel. A requirements file is local to the verified wheel path. See the [verification guide](security.md) for what the result establishes.
