# Command wheels

## Pick the version and inputs

Each recipe is a trusted Python file that binds a `Package` to `recipe`. A package maps wheel platform tags to either single commands (`Asset`) or complete [toolchains](sdks.md) (`SDK`). An `Asset` identifies the release URL, the executable and the license inside the archive. Keep the executable's original name. Pin the archive directly or provide a pinned checksum list with `Pin(url, sha256)`.

This minimal example uses the digest from the [Gum 2.0.2 release](https://github.com/charmbracelet/gum/releases/tag/v2.0.2). Check the producer's evidence again on each update.

```python
from wheel_recipes import Asset, Package

recipe = Package(
    name="local-gum",
    version="2.0.2",
    revision=1,
    runtime="gum",
    license="MIT",
    targets={
        "macosx_13_0_x86_64": Asset(
            url="https://github.com/charmbracelet/gum/releases/download/v2.0.2/gum_2.0.2_Darwin_x86_64.tar.gz",
            binary="gum_2.0.2_Darwin_x86_64/gum",
            license_file="gum_2.0.2_Darwin_x86_64/LICENSE",
            sha256="5374966c7c7199ea879fcaa525ddc6d447a098d3d35496e430a9a1ef38d30485",
        ),
    },
)
```

The [complete Gum recipe](../recipes/gum.py) pins both a checksum list and its Sigstore bundle for five targets. [GitHub CLI](../recipes/gh.py) handles six targets, including a flat Windows ZIP. The [GitHub CLI example](../examples/README.md) explains how to check the release attestations separately.

The optional `runtime` field selects a fixed [storage profile](storage.md) that must match the executable or SDK. Supported values are `gh`, `gum`, `rclone`, `go` and `lean`. These wheels include a standard-library launcher, a cleanup command and a package description. Omitting the field preserves the original direct-command or POSIX SDK layout. The verifier reconstructs each layout from trusted templates.

For archives with a license embedded in a longer document, see [rclone](rclone.md). Set `license_file` to the document path and pass `license_section=LicenseSection("License", "Authors and contributors")` to `Asset`. Each heading must appear exactly once on its own line. The selected bytes include the first heading and stop before the second, preserving the original line endings. The source document may be up to 4 MiB. The selected notice or a standalone license must fit within 1 MiB. The manifest records the headings and the SHA-256 of the included notice.

Use a numeric version with two to four components. A packaging-only release can set `revision=1` to produce `2.0.2.post1` under [PEP 440](https://packaging.python.org/en/latest/discussions/versioning/). A user can request a particular release, pin a wheel hash or install the latest compatible version. Keep versions of the same command in separate environments or request a specific version with [uvx](https://docs.astral.sh/uv/guides/tools/). The generator does not select versions when a command starts.

## Build from a trusted recipe

Run the following examples from the project root using Python 3.11 or later. This walkthrough targets macOS Intel. For Apple Silicon substitute `macosx_13_0_arm64` and `Darwin_arm64`. Use an empty output directory. Commands refuse to overwrite wheels and verified requirements files.

```bash
base=https://github.com/charmbracelet/gum/releases/download/v2.0.2
archive=gum_2.0.2_Darwin_x86_64.tar.gz
mkdir -p inputs
for name in "$archive" checksums.txt checksums.txt.sigstore.json; do
  curl -fLsS --proto '=https' "$base/$name" -o "inputs/$name" || break
done

python3 -B -m wheel_recipes build recipes/gum.py \
  --platform macosx_13_0_x86_64 --from-dir inputs --out-dir dist
```

Omit `--from-dir` for HTTPS downloads. Use `--all` instead of `--platform` to build the entire matrix. If a target fails, earlier wheels may remain. Publish only after all expected targets succeed. Running a recipe, even offline, grants it the builder's permissions. Keep secrets out of the build environment.

## Verify before installing

This optional step compares a received wheel with the upstream release. A normal `pip` or `uv` installation skips it. Follow the [release approval checklist](security.md#decide-what-to-accept) and use a trusted verifier.

```bash
wheel=dist/local_gum-2.0.2.post1-py3-none-macosx_13_0_x86_64.whl
python3 -B -m wheel_recipes verify "$wheel" \
  --archive inputs/gum_2.0.2_Darwin_x86_64.tar.gz \
  --binary gum_2.0.2_Darwin_x86_64/gum \
  --identity 'https://github.com/charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main' \
  --release charmbracelet/gum@v2.0.2 \
  --requirements dist/gum-verified.txt
```

Choose one trust source.

- `--identity` and `--release OWNER/REPO@TAG` check a signed checksum list with an independently installed [Cosign](https://github.com/sigstore/cosign). The verifier checks the GitHub Actions issuer, the expected signer and the calling repository and tag. Cosign may refresh its roots online. Pass `--trusted-root PATH` for a previously authenticated offline Sigstore root.
- `--sha256 HEX` supplies the archive digest obtained directly from the producer.
- `--checksums FILE` uses a separately authenticated GNU-style SHA-256 list. The expected filename must appear exactly once.

The last two options work without Cosign. Reading the expected digest from the wheel itself would defeat the independent comparison.

## Install the verified file

```bash
uv --no-cache --offline --no-python-downloads venv --python "$(command -v python3)" .venv-demo
uv --no-cache --offline pip install \
  --python .venv-demo/bin/python --no-index --no-deps \
  --only-binary :all: --require-hashes -r dist/gum-verified.txt
.venv-demo/bin/gum --version
```

The requirements file records an absolute local URL and the SHA-256 of the entire accepted wheel. uv rejects different bytes if someone replaces that wheel after verification. Use a new environment to avoid reusing a previous installation. If you move the wheel, verify it again with a fresh requirements filename.

## What verification establishes

| Item for Gum 2.0.2 on macOS Intel | SHA-256 |
|---|---|
| Upstream tar.gz | `5374966c7c7199ea879fcaa525ddc6d447a098d3d35496e430a9a1ef38d30485` |
| Original executable | `e0ddf196505545d8e3f8e8f84e9dfbce34dcb100731009993b2eb22a904dd0db` |
| Generated wheel | `41a1882c2eadc06457dde34452eccfce5920035d7504374b9ce7c1ed7db524f8` |

The [producer's list](https://github.com/charmbracelet/gum/releases/download/v2.0.2/checksums.txt) covers the first digest. The generator authenticates input bytes against the recipe pins, reads the two regular files and embeds `.dist-info/upstream.json`. Where available it also includes `upstream.sha256` and `upstream.sigstore.json`. The signed verification mode authenticates the signer of the list.

The verifier never imports the recipe, runs the received code or follows URLs in the wheel. It rebuilds the wheel with fixed entry order, timestamps, modes and uncompressed bytes. The entire result and filename must match. Added launchers, dependencies or `.pth` files fail this check even if the internal `RECORD` has been regenerated.

To inspect just the executable independently, use the standard library.

```python
import tarfile
import zipfile

with tarfile.open("inputs/gum_2.0.2_Darwin_x86_64.tar.gz") as original:
    binary = original.extractfile("gum_2.0.2_Darwin_x86_64/gum").read()
with zipfile.ZipFile(
    "dist/local_gum-2.0.2.post1-py3-none-macosx_13_0_x86_64.whl"
) as wheel:
    print(*wheel.namelist(), sep="\n")
    if (
        wheel.read(
            "local_gum-2.0.2.post1.data/data/share/wheel-recipes/local-gum/bin/gum"
        )
        != binary
    ):
        raise SystemExit("Executable differs from the original")
```

The packager chooses the distribution name, license, platform and packaging revision. An upstream checksum cannot establish the correctness of these declarations, the relationship to source code or the absence of vulnerabilities. Ordinary installation with uv does not run this verifier. A virtual environment does not sandbox the executable.

## Limits and publication checklist

Single-command wheels accept ZIP, tar.gz and tar.zst inputs. On Python 3.11–3.13 install `uv pip install '.[zstd]'` in the active environment before building or verifying tar.zst inputs. Limits are 100 MiB per archive or wheel, 256 MiB per decompressed tar and 1 MiB per evidence file. These inputs are processed in memory. SDKs have [separate limits](sdks.md).

- Check redistribution permissions, notices, name collisions, [PyPI terms](https://policies.python.org/pypi.org/Terms-of-Use/) and [storage quotas](https://docs.pypi.org/project-management/storage-limits/). Prefer publication by the original producer.
- Test each advertised [platform tag](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/) on the minimum supported OS. The generator cannot certify compatibility.
- Separate build and verification from publication credentials. Publish only reviewed outputs using [Trusted Publishing and attestations](https://docs.pypi.org/attestations/producing-attestations/). [Publisher provenance](https://docs.pypi.org/using-pypi/package-security/provenance/) and the producer's archive evidence answer different questions.
- Document the upstream URL, signer, recipe revision, archive, executable and final wheel digests outside the wheel. Provide update history and a security contact.
- Place a notice next to the install command on each package page. Identify the unofficial redistribution, explain that upstream verification is optional and link to the verification instructions for that release.
