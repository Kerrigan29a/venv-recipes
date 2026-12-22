# Historical verification results

21 December 2026 · [Command verification](../docs/recipes.md) · [SDK verification](../docs/recipes.md#sdks)

These measurements describe the original builds. They are separate from the current engine's Python support policy. No package was published to PyPI.

## Engine 0.4.0 and rclone 1.76.1

[Recipe](../recipes/rclone/recipe.py) · [Installation and optional verification](../recipes/rclone/README.md) · [Official archives](https://downloads.rclone.org/v1.76.1/)

All 25 tests passed with CPython 3.12.16 and 3.14.11 on macOS 15.7.4 Intel. Ruff, ty, mypy and the lock consistency check passed. The source distribution includes the recipe, tests and guide. The installed 0.4.0 engine on Python 3.12 reproduced the Intel Mac wheel previously built on Python 3.14.

| Local engine artifact | SHA-256 |
|---|---|
| `wheel_recipes-0.4.0-py3-none-any.whl` | `01e2acda9f39f82303b29495eb47a5aa2482ef8445d735cad2294fceab4ef20a` |
| `wheel_recipes-0.4.0.tar.gz` | `c556faef7a97eaf4ba3e449da4310510826d644b77e8ae6942725bf6e61d0b50` |

The [release checksum file](https://downloads.rclone.org/v1.76.1/SHA256SUMS) has SHA-256 `b696a9be533b6e60112674b04b6e913c82dcd92842bc46e7e215c0cf7b1cb791`. A separate local check with Go's `golang.org/x/crypto/openpgp` v0.46.0 verified its cleartext signature using both the [project key file](https://rclone.org/KEYS) and [maintainer's key file](https://www.craig-wood.com/nick/pub/pgp-key.txt). The fingerprint matched [rclone's signing instructions](https://rclone.org/release_signing/). The engine pins the whole file, including the signature. It has no Go or OpenPGP runtime dependency.

Each ZIP matched the authenticated message and the [GitHub release](https://github.com/rclone/rclone/releases/tag/v1.76.1) asset digest. Each wheel was reconstructed with both the external ZIP digest and the original checksum list in separate checks. Independent comparisons confirmed the executable bytes and the complete license section from `README.txt`, including Windows line endings.

| Platform | Wheel bytes | Wheel SHA-256 |
|---|---:|---|
| `macosx_15_0_x86_64` | 95,153,114 | `080a4f070e8dbe45b4cbae8e4a9212eb06ac8ea1e1568b03ed3671981ab22c39` |
| `macosx_26_0_arm64` | 87,749,362 | `e3543243dad6908f4f5b3894042682a7676ef103b915de81c23d60374bc23725` |
| `manylinux_2_17_x86_64` | 84,690,240 | `806f3c1e87fc2bb61f14e556ad744cd947da1ce4fb8e4ac06f7cdbb997fbced9` |
| `manylinux_2_17_aarch64` | 77,342,018 | `91a6ef8d01b4704cfd336d60d084bbcf0f4b062d091df7879ffa874d5243e843` |
| `win_amd64` | 84,436,156 | `291b6b0741cb7d28c25fffefeb34d3c88923c6a1862bbfe8401b9249ea6e27da` |
| `win_arm64` | 77,043,900 | `7646cc71b397e9229a21a0e1d6d0235ce696a0f80165a3bcee86c85d34df8ab2` |

Only the Intel Mac wheel was retained in `dist/rclone/` and executed. uv 0.14.0 installed it offline using the verified hash. The installed executable matched upstream. With a private home, cache and temporary directory and `RCLONE_CONFIG=/dev/null`, `version`, `config paths`, a local `copy` and `check` succeeded. No remote was configured or contacted by these commands.

Both macOS binaries report `minos 26.0` in `LC_BUILD_VERSION`. The [download page](https://rclone.org/downloads/) listed macOS 12. The local Intel tag reflects the successful 15.7.4 test. Apple Silicon retains 26.0 pending testing. Both Linux files were statically linked ELF binaries with `CGO_ENABLED=0`. Windows files were PE32+ for the expected CPUs. Target compatibility and mounting features need separate validation before distribution.

## Engine 0.3.0

All 22 tests passed with warnings treated as errors on CPython 3.11.18, 3.12.16, 3.13.18, 3.14.11 and 3.15.3 on macOS Intel. The first three used the optional Zstandard extra. A second 3.11 run without the extra passed 21 tests and skipped the Zstandard round trip. Testing on 3.15 exposed an ambiguous gzip open mode for temporary files, now set explicitly to read-only.

The new wheel was installed with its optional Zstandard decoder into an empty CPython 3.11.18 environment. Running the installed command outside the source tree reproduced the GitHub CLI 2.108.0 Intel Mac wheel recorded below. The standalone comparison also matched all 42,798,192 bytes from the official release against the third-party PyPI wheel. The Zstandard tests used small synthetic archives. The full Lean measurements below belong to the previous engine.

The development lock was resolved using a temporary local snapshot of the PyPI release metadata. The final lock points to PyPI. All 323 artifact URLs and digests were checked against the release metadata and `uv lock --check` passed. The local test used uv 0.14.0, Ruff 0.17.8, ty 1.5.0 and mypy 2.5.0.

| Local engine artifact | SHA-256 |
|---|---|
| `wheel_recipes-0.3.0-py3-none-any.whl` | `772d3fc178c7f3efd78c58050633d134ab872e6f7698ed387544b341f84da99a` |
| `wheel_recipes-0.3.0.tar.gz` | `9ce40a910e28ce9f1f6d3cb4679f77882715a7e424169e76973c9508ab40c37c` |

## Go 1.27.5 and Lean 4.37.1

All eight recipe pins were compared with the [Go download catalog](https://go.dev/dl/?mode=json&include=all) and [Lean release digests](https://api.github.com/repos/leanprover/lean4/releases/tags/v4.37.1). Four [Go archives](https://go.dev/dl/#go1.27.5) and two [Lean archives](https://github.com/leanprover/lean4/releases/tag/v4.37.1) were downloaded with curl. Wheels were built locally with Python 3.14.11. The urllib transport was tested with simulated responses. Engine 0.2.0 passed 21 tests on Python 3.14.11 and 20 on Python 3.9.6, which lacked the standard library's Zstandard module.

| SDK | Platform | Tree files | Wheel bytes | Wheel SHA-256 |
|---|---|---:|---:|---|
| Go | `linux_aarch64` | 15674 | 76065620 | `d58f3dc48da9c201d8469c429153ccdab68b6b55e12bf4fff58b2dd8555e23b2` |
| Go | `linux_x86_64` | 15674 | 79733540 | `75c656af6892f1d32afea26b1df6522be0cfdfecf7ebaf6416f3a3ad8c0e07ee` |
| Go | `macosx_13_0_arm64` | 15674 | 77132116 | `a596f6a9b3f1e0ce4766b1f885f182d95bb7aeb81711906fcd3dc194ec1e124e` |
| Go | `macosx_13_0_x86_64` | 15674 | 80774516 | `e0491ea96eb25881f4133c8bb3c600f51b776c3b88e54a48bb10fd891cd6aa21` |
| Lean | `linux_x86_64` | 18724 | 1015288491 | `dff06b2e20bcfd54cf212beaff654701e538bb13300ce4fd50d2a0dcc53755a7` |
| Lean | `macosx_13_0_x86_64` | 18687 | 985284067 | `8b76963c4437b2c5d7654f4b9c1d7e7661dfacf89859af6efc048581aabfcd5b` |

Each reconstruction used the external digest of the upstream archive. The Go wheels were also reproduced on Python 3.9.6. A separate check compared the hash and executable bits of each file in both Intel Mac SDKs and Lean for Linux x86-64 against their tar archives. All matched, including the 13 internal links represented as copies in the Linux wheel.

### macOS 15.7.4 Intel with uv 0.14.0

- Installation worked offline with `--require-hashes` on Python 3.9 and 3.14. The tests included a prefix with spaces and a symlink to `go`.
- Go reported `go1.27.5 darwin/amd64`. A standard library program was formatted, compiled and run with `GOPROXY=off`. The SDK, cache, configuration and telemetry directories reported by `go env` were inside the environment.
- Lean 4.37.1 checked a proof importing `Std`. Both `lean --run` and an executable built and linked by Lake produced the expected result without Elan.
- The temporary home remained empty. Uninstall removed seven commands and every SDK file. Empty directories and 38 MiB of runtime data remained inside the environment. Lake's project files persisted until the temporary project was removed.

Only the two Intel Mac wheels were executed and kept in `dist/sdk/`. The Lean ARM64 pins were checked against published digests. Those two archives were not downloaded.

## Single-command wheels from engine 0.1.0

Eleven wheels were built using Python 3.9.6 and verified with Python 3.14.11. The installed verifier was also tested on 3.9.6. Only the Mac Intel builds were run. Compatibility claims for other platforms still need testing on those targets.

## Gum 2.0.2

The [signed upstream list](https://github.com/charmbracelet/gum/releases/tag/v2.0.2) was checked with Cosign 3.1.7 and the [pinned Sigstore root](https://github.com/sigstore/root-signing/blob/f3d17a5c80785ee8f04c5f6d4aee85e12a9cd986/targets/trusted_root.json). The verifier's digest matched the [Cosign release](https://github.com/sigstore/cosign/releases/tag/v3.1.7). This assumes initial trust in those sources.

The certificate identified the shared workflow `charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main`, called from `charmbracelet/gum` for `refs/tags/v2.0.2`. Incorrect identities, repositories and tags failed the check.

### `local_gum-2.0.2-py3-none-macosx_13_0_arm64.whl`

- [Upstream archive](https://github.com/charmbracelet/gum/releases/download/v2.0.2/gum_2.0.2_Darwin_arm64.tar.gz) · `4777a69b1170b8db23c95d5889fb32186cfda1a3ac950d339aa17e3513633890`
- `gum_2.0.2_Darwin_arm64/gum` · `74cab6235944c0e39e69edfceef81150064687dd29cacec5ec1e954637f55d0c`
- Local wheel · `b62bd79784a232d9446b130ef10a864c94ab490505dddde27952a46675d29ac7`

### `local_gum-2.0.2-py3-none-macosx_13_0_x86_64.whl`

- [Upstream archive](https://github.com/charmbracelet/gum/releases/download/v2.0.2/gum_2.0.2_Darwin_x86_64.tar.gz) · `5374966c7c7199ea879fcaa525ddc6d447a098d3d35496e430a9a1ef38d30485`
- `gum_2.0.2_Darwin_x86_64/gum` · `e0ddf196505545d8e3f8e8f84e9dfbce34dcb100731009993b2eb22a904dd0db`
- Local wheel · `83c895c1df22299ce41f44b969b790009e7f2b4cf5ddd9fcdcf5bb1c541d0605`

### `local_gum-2.0.2-py3-none-manylinux_2_17_aarch64.whl`

- [Upstream archive](https://github.com/charmbracelet/gum/releases/download/v2.0.2/gum_2.0.2_Linux_arm64.tar.gz) · `8ebf8b54ec1e8c81f2bb58b59ff9b70998186a4d11375f0cf357b80e0ccfa1d5`
- `gum_2.0.2_Linux_arm64/gum` · `fc96f57edf6c01bbe7d69e43373ce15bcefb91032733d5c7f0864a0f898e661e`
- Local wheel · `31b238747a16faac8f3ebc23a84785364cc1090f5c8f2eae3f6f880d6d0b5987`

### `local_gum-2.0.2-py3-none-manylinux_2_17_x86_64.whl`

- [Upstream archive](https://github.com/charmbracelet/gum/releases/download/v2.0.2/gum_2.0.2_Linux_x86_64.tar.gz) · `d842e06d93dbed90af48cb8dd10698db6f22e331fc40346bb37bbc753109edc2`
- `gum_2.0.2_Linux_x86_64/gum` · `279fb12ba05ebfec7ef77707c3874800b42acdc4d62f83d854b780d91db5e034`
- Local wheel · `19ff5b5ed27e271d302ed82836b9b1cb1f9eb14d985c50327bb38e663948dd1f`

### `local_gum-2.0.2-py3-none-win_amd64.whl`

- [Upstream archive](https://github.com/charmbracelet/gum/releases/download/v2.0.2/gum_2.0.2_Windows_x86_64.zip) · `0397091dec9b4e8f00e02b90fd3eb07bf45acabbdb61d67437950f18e03a8b79`
- `gum_2.0.2_Windows_x86_64/gum.exe` · `cd1cb7c44ccf5c19535c98d2afc55e677dda3023c9662af9322176f9e9f9835f`
- Local wheel · `5101bf97e2fefe1fd63ec568a43794319834e93126bcd8ab6770670904dceb5c`

## GitHub CLI 2.108.0

All six archives matched the [official checksum list](https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_checksums.txt). An offline check of the [GitHub build attestation](https://github.com/cli/cli/attestations/82497047) identified the [release workflow](https://github.com/cli/cli/blob/2f28d66fec4786d7e0fe6e549407932b73435b81/.github/workflows/deployment.yml) for all six archives. The check used the release's own executable as the verifier.

The six third-party [`gh-cli-bin` wheels](https://pypi.org/project/gh-cli-bin/2.108.0/) contained byte-identical executables. Their PyPI attestations identified a separate publisher, `conduit-intelligence/gh-cli-wheel`, whose workflow was private at signing. The local wheels measured below include embedded evidence.

### `local_gh-2.108.0-py3-none-macosx_13_0_arm64.whl`

- [Upstream archive](https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_macOS_arm64.zip) · `1d64e18a3b08c9c22109179b4c7e71efee59851afdcf36a67f0dbedbb77dc509`
- `gh_2.108.0_macOS_arm64/bin/gh` · `c4e10bba44aa5b8cc93233174b03479b85c9bb312c415d9757bac1dfbc51ad70`
- Local wheel · `ad9b03f5fc160d09c2249a5ab3d319fbc3a08fa33da2cb2933b911fe2aee5da3`

### `local_gh-2.108.0-py3-none-macosx_13_0_x86_64.whl`

- [Upstream archive](https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_macOS_amd64.zip) · `6cbee34b495083414c5d24539741b1cd0628ac96f8ee1007ca205f1a4a3f50c4`
- `gh_2.108.0_macOS_amd64/bin/gh` · `d5c3af438b5d64bb440b6c170f27b5d7c9e8bdec9d0528fa6124e35de6c42d19`
- Local wheel · `38e1353be8b9af2641f307b2acbb0786164a04259b04d2cc345100a61788a93b`

### `local_gh-2.108.0-py3-none-manylinux_2_17_aarch64.whl`

- [Upstream archive](https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_linux_arm64.tar.gz) · `46bb1b078dc84ce817b6a14dc1eeb3e1d7c7e6c16f61a84b73ed8a2f4466df02`
- `gh_2.108.0_linux_arm64/bin/gh` · `d7f9fa5505fb353d7d9f885a63d5a5e18aa537a85311139a3d4f4e60c1437c36`
- Local wheel · `ed0785445da1bb32067036769d2e444b9b75a90defab985ecc220d504466d524`

### `local_gh-2.108.0-py3-none-manylinux_2_17_x86_64.whl`

- [Upstream archive](https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_linux_amd64.tar.gz) · `09e70fd99387e52be0194131aafbac111d3404970ccc0a936f77654bba5f691e`
- `gh_2.108.0_linux_amd64/bin/gh` · `2b97bfda7384af0f6015b4dbe90e5179e85d875e0f074d83b29a38c62ac11bba`
- Local wheel · `810beae2bb350d186d0ad45e4ed35add2baaadeca6dcf720ad11010c561527ef`

### `local_gh-2.108.0-py3-none-win_amd64.whl`

- [Upstream archive](https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_windows_amd64.zip) · `fbf16c540c4c167fd0b55da15e52cd62ee47a36bdb54e3092583699eff301ef7`
- `bin/gh.exe` · `0f91a3524706cd8dd4842ba269d972952683e5380dbf73c86330195e7a6e8cab`
- Local wheel · `dd3fc51a18026f5faae1b7418ca99fd9ed2a39cc90999313c000744d0ec7bd67`

### `local_gh-2.108.0-py3-none-win_arm64.whl`

- [Upstream archive](https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_windows_arm64.zip) · `b5c83ab9c836e89ebbe779902495565903b9eddf98688c7bf4af8898693c087e`
- `bin/gh.exe` · `d216e0f79972f67483bad2b48ee9c5b4a3d05f215091ec414601cda50e2c5dc7`
- Local wheel · `ab2a5df637a0f41dc516b56e44669e5a83738d9429ef7f822a088e3528f9a087`
