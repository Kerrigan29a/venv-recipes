# Native binaries in a disposable virtual environment

Investigation from 18 December 2026, updated after the SDK experiments on 21 December. See [GitHub CLI verification results](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/notes/verification.md#github-cli-21080), [SDK instructions](../docs/recipes.md#sdk-managers) and [distribution options](standards.md).

For one version per project, let the environment choose the executable. The key trust question is **when the user obtains the binary**. A pinned wheel hash covers everything inside that wheel. Anything fetched later needs an independent integrity check.

## Packages examined

The investigation covered wheel contents, metadata, advertised commands and available build scripts. Native samples were for Intel Macs except for GitHub CLI, where all six targets were compared. The observations apply to the releases examined.

| Distribution | Contents and delivery |
|---|---|
| [gh-cli-bin 2.108.0](https://pypi.org/project/gh-cli-bin/2.108.0/) | A third party packages [GitHub CLI](https://github.com/cli/cli/releases/tag/v2.108.0) directly as `gh` or `gh.exe` plus two optional Python modules. All six executables matched upstream. |
| [Showboat 0.6.1](https://pypi.org/project/showboat/0.6.1/) | A Python launcher calls `showboat/bin/showboat`. [The workflow](https://github.com/simonw/showboat/blob/d531261b8faf0c388b02c7891d50f1f47c3e2b52/.github/workflows/publish.yml) compiles Go separately for GitHub Releases and PyPI. |
| [git-annex 10.20261208](https://pypi.org/project/git-annex/10.20261208/) | The [Mac build](https://github.com/psychoinformatics-de/git-annex-wheel/blob/03b79236be466f7948cef5c9691631842dc00ed9/.github/workflows/build-macos-intel.yaml) compiles a Haskell submodule and includes four commands, three dynamic libraries and the libmagic database. The [launcher](https://github.com/psychoinformatics-de/git-annex-wheel/blob/03b79236be466f7948cef5c9691631842dc00ed9/src/git_annex/__init__.py) preserves `argv[0]` for `git-annex-shell`, `git-remote-annex` and `git-remote-tor-annex`. |
| [go-bin 1.27.5](https://pypi.org/project/go-bin/1.27.5/) | A [Hatchling hook](https://github.com/jmelahman/go-bin/blob/a1c14579772fe7ef98feb9cbe53d92cb1bf8184b/hatch_build.py) downloads an SDK from go.dev at build time and selects subdirectories. The wheel contains sources, libraries, tools and a Python launcher that sets `GOROOT`. Only `go` is exposed, although `gofmt` is present internally. |
| [govm 0.1.0](https://pypi.org/project/govm/0.1.0/) | A 21.4 kB Python manager depends on Click and tqdm. [Its implementation](https://github.com/arief05652/govm/blob/03c8ded7b731c0d737f1be28cb89f53c6390feb4/src/govm/core.py) downloads Go from go.dev during `govm install`. `govm use` switches links. |
| [nodeenv 1.12.0](https://pypi.org/project/nodeenv/1.12.0/) | A Node environment builder. [Version resolution and binary downloads](https://github.com/ekalinin/nodeenv/blob/02812054aec71288b9d5d817090518d039a50073/nodeenv.py) happen when invoked. It can also compile from source or reuse a system Node installation. |
| [nodejs-wheel](https://pypi.org/project/nodejs-wheel/) | Version 24.19.0 exposes `node`, `npm`, `npx` and `corepack`. The universal wheel depends on the matching [nodejs-wheel-binaries](https://pypi.org/project/nodejs-wheel-binaries/) version containing Node and npm. The Python installer tracks both wheels. This is an unofficial redistribution. |
| [lean-runtime 4.33.0.1](https://pypi.org/project/lean-runtime/4.33.0.1/) | A universal 823 kB wheel provides the proof-checking command `lean-runtime`. It can reuse a compatible Elan installation, acquire a private environment or record its own lock. It does not expose `lean` and `lake` directly. |

### What the comparisons established

**GitHub CLI has multiple similar package names.** [gh-cli](https://pypi.org/project/gh-cli/) and [github-cli](https://pypi.org/project/github-cli/) are distinct from `gh-cli-bin`. The latter links to the upstream repository while the certificate names a different repository that was private at signing. The comparison covered the executable and the other six files in each wheel.

**Separate builds can legitimately differ.** Both Showboat executables reported commit `d531261b` and Go 1.24.12 through `go version -m`. The GitHub executable was 5,885,360 bytes with `-trimpath`. The PyPI executable was 5,909,952 bytes without it. [go-to-wheel](https://github.com/simonw/go-to-wheel/blob/eb9c343a6bd3c4da4c7bcb4a6106c8fd67cc10a8/go_to_wheel/__init__.py) accepts a Go module with `go.mod` and builds eight wheels by default with `GOOS`, `GOARCH` and `CGO_ENABLED=0`. Its internal `build_wheel` function also accepts a prebuilt binary path.

**Compare SDK contents file by file.** The verified [Go 1.27.5 Intel Mac archive](https://go.dev/dl/#go1.27.5) had 15,674 regular files. All 12,098 files shared with the `go/` tree in the `go-bin` wheel matched byte for byte. The only addition there was [`go/__init__.py`](https://github.com/jmelahman/go-bin/blob/a1c14579772fe7ef98feb9cbe53d92cb1bf8184b/src/go/__init__.py). That comparison covered contents only. The later [SDK experiment](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/notes/verification.md) also checked executable bits.

## How version managers choose an executable

Managers resolve a version or alias such as `stable` or `22.x` against a catalog, select a compatible build and keep versions under separate paths. The selection mechanism determines which process sees an update.

| Mechanism | Selection and consequences |
|---|---|
| One virtual environment per version | Activation prepends `.venv/bin` to `PATH`. Two terminals can use different versions without changing a shared selector. Each environment retains one version of a distribution. |
| govm links | `install` stages downloads and moves them to `$GOVM_ROOT/versions/goX.Y.Z`. `use` updates `current` and links `bin/go` and `bin/gofmt` directly to the chosen version. Future invocations using that directory see the change. |
| [pyenv](https://github.com/pyenv/pyenv#understanding-python-version-selection) and [asdf](https://asdf-vm.com/guide/introduction.html) | Shims choose a version at invocation. Pyenv reads `PYENV_VERSION`, the nearest `.python-version` and its global default in order. Asdf uses `.tool-versions` and plugins. Shared installations require trust in selectors and plugins. |
| [Elan](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Managing-Toolchains-with-Elan/) | Commands proxy through a manager that selects a toolchain, downloads missing files when necessary and delegates. Versions share `ELAN_HOME`. |
| [mise](https://mise.jdx.dev/dev-tools/mise-lock.html) | Depending on the provider, `mise.lock` can record versions, URLs and hashes per target. The [aqua backend](https://mise.jdx.dev/dev-tools/backends/aqua.html) can use signatures and provenance when its recipe supplies them. |

In Venv Recipes the active version belongs to a single environment. An approved lock allows an offline selection without reading local project configuration. A manager resolves releases by policy, verifies the archive, stages the files and replaces its selector only after checking the installation.

### Lean 4

A temporary Elan install without profile changes used two stub executables. `elan`, `lean` and `lake` were hard links to the same file. These tests checked selection and argument forwarding only.

| Condition | Result |
|---|---|
| Default B, no project file | `demoB` |
| Parent directory has `lean-toolchain` selecting A | `demoA` |
| Same project with `ELAN_TOOLCHAIN=demoB` | `demoB` |
| Same variable and `lean +demoA --hello` | `demoA --hello` |
| Variable unset and `elan override set demoB` in the subdirectory | `demoB` |

## What survives environment removal

`uv pip install --python .venv/bin/python` targets the named environment. `uv add --dev` and `uv sync --locked` keep project configuration and a lock outside the environment. [Exact synchronization](https://docs.astral.sh/uv/concepts/projects/sync/) can remove undeclared manual installs. `uv tool install` creates a separate persistent environment. Check `uv tool dir`, `uv tool dir --bin` and [`UV_TOOL_DIR` and `UV_TOOL_BIN_DIR`](https://docs.astral.sh/uv/reference/environment/).

`uvx --isolated --from gh-cli-bin==2.108.0 gh --version` avoids reusing the persistent install. [uvx](https://docs.astral.sh/uv/concepts/tools/) may still leave cache files. For disposable sessions choose an installed interpreter with `uv --no-cache --no-python-downloads` or set `UV_CACHE_DIR="$PWD/.venv/uv-cache"` after creating the environment. See [uv caching](https://docs.astral.sh/uv/concepts/cache/).

| Program | State worth checking |
|---|---|
| GitHub CLI | `GH_CONFIG_DIR` controls configuration. Even `gh --version` created `~/.local/state/gh/device-id` in the test. The [recipe](../recipes/gh/README.md#storage-and-cleanup) redirects state and disables telemetry. [`gh auth login`](https://cli.github.com/manual/gh_auth_login) can store credentials in the OS keychain. |
| Node | On Unix, `nodeenv --python-virtualenv .venv --node=24.24.0 --isolate-npm` changes activation. Reactivate it. Other packages may need [npm cache, user configuration and prefix settings](https://docs.npmjs.com/cli/npm/). Project `node_modules` and installation scripts have independent effects. |
| Go | Point [`GOPATH`, `GOCACHE` and `GOMODCACHE`](https://pkg.go.dev/cmd/go#hdr-Environment_variables) at absolute environment paths. [`GOTOOLCHAIN=local`](https://go.dev/doc/toolchain) prevents automatic compiler switching. Modules may still be downloaded. |
| govm | Set `GOVM_ROOT="$PWD/.venv/govm"`, prepend `$GOVM_ROOT/bin` to `PATH` and use `govm use --no-path VERSION`. Removing the active version in 0.1.0 while another remains can call `use` with defaults that edit shell profiles. |
| Git, git-annex and Lake | Repository edits, objects, downloads and build directories can survive CLI removal. Use a temporary working directory as well for disposable experiments. |

## Trust policy

Check the upstream project link, [PyPI provenance](https://docs.pypi.org/api/integrity/) and expected workflow identity. [A valid signature](https://docs.pypi.org/attestations/security-model/) can still come from a compromised authorized build. Inspect the archive before importing it, including `Requires-Dist`, launchers, libraries and [`.pth` files](https://docs.python.org/3/library/site.html). Compare the executable with authenticated upstream bytes or reproduce an independent build.

Keep reviewed versions, URLs and SHA-256 digests outside the environment. [Hash checking and binary-only installation](https://pip.pypa.io/en/stable/topics/secure-installs/) reduce choices during installation. [Offline mode](https://docs.astral.sh/uv/reference/cli/) applies to uv. The installed program retains the user's permissions and network access.

```bash
uv --no-cache --no-python-downloads --offline pip install \
  --python .venv/bin/python --no-index --find-links ./wheels \
  --only-binary :all: --require-hashes -r requirements.txt
```

The reviewed download paths in nodeenv, govm and the go-bin build hook lacked an explicit comparison with a preapproved archive digest. The first two download on the user's machine. The hook downloads during build. Check the [Go sums](https://go.dev/dl/) or [signed Node list](https://nodejs.org/dist/v24.24.0/) separately. Keep credentials and SSH agents out of untrusted tests and use OS-level isolation if the executable is untrusted.
