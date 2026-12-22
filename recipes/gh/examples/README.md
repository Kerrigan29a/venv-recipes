# GitHub CLI in a disposable environment

[Project](../README.md) · [Standalone program](gh.py) · [Pinned artifacts](gh-2.108.0.json)

The executable in each of six [gh-cli-bin 2.108.0 wheels](https://pypi.org/project/gh-cli-bin/2.108.0/) matched the corresponding [GitHub CLI release](https://github.com/cli/cli/releases/tag/v2.108.0) byte for byte. A third party published the wheels. This result applies only to the twelve files pinned in the JSON file.

## Compare the executables

From the repository root, use Python 3.11 or later. This standalone program checks digests before opening either archive, compares binaries and lists other wheel entries without installing or running them.

```bash
python3 -I recipes/gh/examples/gh.py macosx_13_0_x86_64 --compare
```

| Target | Executable size in bytes | SHA-256 prefix in both sources |
|---|---:|---|
| `macosx_13_0_x86_64` | 42,798,192 | `d5c3af438b5d` |
| `macosx_13_0_arm64` | 39,519,776 | `c4e10bba44aa` |
| `linux_x86_64` | 41,722,016 | `2b97bfda7384` |
| `linux_aarch64` | 38,731,936 | `d7f9fa5505fb` |
| `win_amd64` | 42,445,624 | `0f91a3524706` |
| `win_arm64` | 38,970,168 | `d216e0f79972` |

Pass `--from-dir DIR` to read local copies under their original filenames. Omit `--compare` to use only the upstream archive. The script checks the pinned hashes. The signature checks described below were performed separately.

## Build a wheel locally

This Bash example targets macOS 13 or later on Intel. The subshell removes its own temporary directory when it exits.

```bash
(
  set -eu
  platform=macosx_13_0_x86_64
  base=$(mktemp -d)
  trap 'rm -rf -- "$base"' EXIT
  export UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never
  uv --offline venv --python "$(command -v python3)" "$base/.venv"
  python3 -I recipes/gh/examples/gh.py "$platform" --build "$base/wheels"
  uv --offline pip install --python "$base/.venv/bin/python" \
    --no-index --no-deps "$base/wheels/gh_local-2.108.0-py3-none-$platform.whl"

  export XDG_STATE_HOME="$base/.venv/state" XDG_CACHE_HOME="$base/.venv/cache"
  export GH_CONFIG_DIR="$base/.venv/gh" GH_TELEMETRY=disabled
  export GH_NO_UPDATE_NOTIFIER=1 GH_NO_EXTENSION_UPDATE_NOTIFIER=1
  "$base/.venv/bin/gh" --version
)
```

The example produces `gh-local`, a separate distribution from the generator's `local-gh`. Both install `gh`, as does `gh-cli-bin`. Choose one per environment. This example follows the [GoReleaser layout](https://github.com/cli/cli/blob/v2.108.0/.goreleaser.yml), copies the license and binary, omits manuals and completions, and produces `METADATA`, `WHEEL` and `RECORD`. Its Linux tags do not claim manylinux or musllinux compatibility. On Windows the command is `Scripts\gh.exe`.

## Install the inspected PyPI wheel

This digest selects the third-party Intel Mac wheel. Use an empty environment.

```bash
uv --no-cache --no-python-downloads pip install \
  --python .venv/bin/python --only-binary :all: --require-hashes -r - <<'REQ'
gh-cli-bin==2.108.0 --hash=sha256:ee2b39c1aecb629893c36615d4558089f2eed3b52b5c2babdab0e70b0aab6799
REQ
```

## Evidence and limits

1. **GitHub.** The SHA-256 values matched the [release API](https://api.github.com/repos/cli/cli/releases/tags/v2.108.0). An offline `gh attestation verify` check used the [build attestation](https://github.com/cli/cli/attestations/82497047) covering all six archives and this [Sigstore root](https://github.com/sigstore/root-signing/blob/f3d17a5c80785ee8f04c5f6d4aee85e12a9cd986/targets/trusted_root.json). The signer was [deployment.yml](https://github.com/cli/cli/blob/2f28d66fec4786d7e0fe6e549407932b73435b81/.github/workflows/deployment.yml) in `cli/cli` on `refs/heads/trunk` at the commit below.
2. **PyPI.** Hashes matched the [PyPI API](https://pypi.org/pypi/gh-cli-bin/2.108.0/json). The signed fields from the [integrity API](https://pypi.org/integrity/gh-cli-bin/2.108.0/gh_cli_bin-2.108.0-py3-none-macosx_12_0_x86_64.whl/provenance) were converted to Sigstore bundles to verify the [PyPI Publish predicate](https://docs.pypi.org/attestations/publish/v1/). All six signatures identified `conduit-intelligence/gh-cli-wheel/.github/workflows/release.yml` on `main` at `8c98c5201f7b975637f7b3c9b5cd293fbc459edc`. The repository was private at signing time. Its workflow could not be audited.
3. **Contents.** All seven entries in each wheel were accounted for in `RECORD`. In addition to the executable, there were a license, three metadata files and two Python modules identical across platforms. The modules locate `gh` for `python -m gh_cli_bin`, with a fallback to `PATH`. Direct invocation of the installed binary bypasses those modules. No Python dependencies were declared.
4. **Historical tests.** On macOS 15.7.4 Intel, Python 3.9.6 and uv 0.13.10, both the PyPI and local wheel were installed separately offline. Both returned `2.108.0 (2026-12-16)`. Installed bytes matched upstream and uninstall removed the command. The local wheel also worked with `uv tool install` and `uvx --isolated`. A modified ZIP and an invalid wheel hash failed verification. Six local wheels were built, including two identical builds for the same Mac. Only the Mac Intel executable was run.

The original signature experiment trusted the release's own `gh` after inspecting its digest and contents. For an independent check, start with a trusted verifier and roots. See [offline verification](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/verify-attestations-offline), [Cosign instructions](https://github.com/cli/cli/blob/v2.108.0/README.md) and [PyPI attestation verification](https://docs.pypi.org/attestations/consuming-attestations/). Attestations identify publishers. They cannot establish that a binary is safe.

With trusted tools and an existing release ZIP, check the signer and source commit online.

```bash
gh attestation verify gh_2.108.0_macOS_amd64.zip --repo cli/cli \
  --signer-workflow cli/cli/.github/workflows/deployment.yml \
  --source-ref refs/heads/trunk \
  --source-digest 2f28d66fec4786d7e0fe6e549407932b73435b81

wheel=$(python3 -I -c 'import json; print(json.load(open("recipes/gh/examples/gh-2.108.0.json"))["macosx_13_0_x86_64"]["wheel"])')
pypi-attestations verify pypi \
  --repository https://github.com/conduit-intelligence/gh-cli-wheel "$wheel"
```

**State outside the environment.** Even with a temporary home, `GH_CONFIG_DIR` and update checks disabled, `gh --version` created `$HOME/.local/state/gh/device-id`. Setting `XDG_STATE_HOME` redirected the file. With [`GH_TELEMETRY=disabled`](https://docs.github.com/en/github-cli/github-cli/github-cli-telemetry) it was absent in a clean run. This example does not log in or establish where other commands write.
