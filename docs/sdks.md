# Go and Lean SDK wheels

[Go 1.27.5](../recipes/go.py) and [Lean 4.37.1](../recipes/lean.py) are independent packages. Each wheel contains the selected SDK and standard library. See [publication limits](publishing.md#local-targets) for eligible targets.

## Install the local samples on an Intel Mac

[Build the wheels](#build-for-another-platform) using `platform=macosx_13_0_x86_64` and [verify them](#verify-the-original-archives) to create the two requirements files.

Start in the project root and allow at least 4 GB of free space for the installed tools plus temporary installation space.

> The commands below check the wheel hashes in the generated requirements. Use them if you trust that file. To also compare the wheels with the official Go and Lean archives, [run the optional verification first](#verify-the-original-archives).

```bash
uv --no-cache --offline --no-python-downloads venv --python /usr/bin/python3 .venv-sdk
uv --no-cache --offline pip install --python .venv-sdk/bin/python \
  --no-index --no-deps --only-binary :all: --require-hashes -r inputs/go-verified.txt -r inputs/lean-verified.txt

source .venv-sdk/bin/activate
go version
go env GOROOT GOTOOLCHAIN GOCACHE
lean --version
lake --version
lean --print-prefix
```

To install one SDK, pass a requirements file containing only the corresponding line. The hashes protect against replacement after approval. An attacker who controls both a file and its hash can replace both.

| Distribution | Commands in the environment | SDK location under the environment prefix |
|---|---|---|
| `local-go` | `go`, `gofmt` | `share/wheel-recipes/local-go/` |
| `local-lean` | `lean`, `lake`, `leanc`, `leanchecker`, `leanmake` | `share/wheel-recipes/local-lean/` |

Each [launcher](../wheel_recipes/_runtime.py) resolves its environment prefix at runtime and runs an original binary. Neither the engine nor a Zstandard decoder is needed to install a finished wheel.

## Version selection and cleanup

The [Go launcher](../wheel_recipes/readmes/go.md) selects the bundled `GOROOT` and [`GOTOOLCHAIN=local`](https://go.dev/doc/toolchain). The [Lean launcher](../wheel_recipes/readmes/lean.md) runs without Elan. Check the project's `lean-toolchain` requirements first.

See [storage and cleanup](storage.md) for private settings, caches, overrides, and the optional Lake project cleanup. Older local wheels without `.post1` use the original POSIX launchers and lack the cleanup commands.

## Build for another platform

| System | Platform tag | Go archive | Lean archive |
|---|---|---|---|
| macOS Intel | `macosx_13_0_x86_64` | `go1.27.5.darwin-amd64.tar.gz` | `lean-4.37.1-darwin.tar.zst` |
| macOS Apple Silicon | `macosx_13_0_arm64` | `go1.27.5.darwin-arm64.tar.gz` | `lean-4.37.1-darwin_aarch64.tar.zst` |
| Linux x86-64 | `linux_x86_64` | `go1.27.5.linux-amd64.tar.gz` | `lean-4.37.1-linux.tar.zst` |
| Linux ARM64 | `linux_aarch64` | `go1.27.5.linux-arm64.tar.gz` | `lean-4.37.1-linux_aarch64.tar.zst` |

The Linux tags are for local use. Compatibility with manylinux and musllinux has not been certified. Both Mac recipes use the [Go 1.27 minimum](https://go.dev/wiki/MinimumRequirements). Execution was tested on macOS 15.7.4 Intel.

For the following commands activate an environment with Python 3.11 or newer. On Python 3.11–3.13 install `uv pip install '.[zstd]'` to read Lean's tar.zst archives. This selects [backports.zstd](https://pypi.org/project/backports.zstd/1.9.0/) only on those versions. Python 3.14 and newer use the standard library. Building Go needs neither additional package nor compiler.

```bash
platform=macosx_13_0_arm64
python -B -m wheel_recipes build recipes/go.py --platform "$platform" --out-dir dist/new
python -B -m wheel_recipes build recipes/lean.py --platform "$platform" --out-dir dist/new
```

Use `--from-dir inputs` to reuse downloads with their original filenames. Otherwise the generator downloads over HTTPS. Review the recipe before running it. Each SDK archive is copied to a private temporary file and hashed before the generator reads the tar contents. Files are compressed individually.

## Verify the original archives

Obtain the archive SHA-256 independently from [Go](https://go.dev/dl/#go1.27.5) or from the matching asset's `digest` in the [Lean release API](https://api.github.com/repos/leanprover/lean4/releases/tags/v4.37.1). Check the [Lean release](https://github.com/leanprover/lean4/releases/tag/v4.37.1) and use a trusted installation of the verifier. These examples target macOS Intel.

```bash
mkdir -p inputs
go_file=go1.27.5.darwin-amd64.tar.gz
lean_file=lean-4.37.1-darwin.tar.zst
curl -fLsS --proto '=https' "https://go.dev/dl/$go_file" -o "inputs/$go_file"
curl -fLsS --proto '=https' \
  "https://github.com/leanprover/lean4/releases/download/v4.37.1/$lean_file" -o "inputs/$lean_file"

python -B -m wheel_recipes verify dist/new/local_go-1.27.5.post1-py3-none-macosx_13_0_x86_64.whl \
  --sdk go --archive "inputs/$go_file" \
  --sha256 830cfc7aa9cac957f03908131bee2a0e0e5d5b22f1596e2b5dcdd8740e1ee597 \
  --requirements inputs/go-verified.txt

python -B -m wheel_recipes verify dist/new/local_lean-4.37.1.post1-py3-none-macosx_13_0_x86_64.whl \
  --sdk lean --archive "inputs/$lean_file" \
  --sha256 ec5de78c1ee5749b68de230e7181211d99ab79517b674d63f05ddeee94682b27 \
  --requirements inputs/lean-verified.txt
```

After both commands succeed, use the generated requirements files in the installation step. Each new requirements file contains an absolute local path and the approved wheel hash. Choose fresh paths for subsequent checks.

The verifier rebuilds the wheel without running the recipe or downloaded code. It compares the filename and entire SHA-256, including launchers, libraries, licenses, metadata and `RECORD`. Inspect `.dist-info/upstream.json` for evidence. Internal links become file copies. Paths outside the root, duplicate entries, dangling links, cycles and devices are rejected. File modes are normalized to 0644 or 0755.

Upstream hashes rely on the channel providing them. This SDK verification mode does not check producer signatures. It also cannot vouch for the redistributor's identity, package name, license declaration or platform tag. Different DEFLATE implementations can produce different bytes and fail strict verification. The local sample wheels were built with zlib 1.2.12.

Per SDK, the engine limits the input to 1 GiB, the expanded tree to 6 GiB and the wheel to 2 GiB. Lean needs temporary space for reconstruction and exceeds the [default PyPI file limit](https://docs.pypi.org/project-management/storage-limits/). Use local files or an index that accepts the artifact size.
