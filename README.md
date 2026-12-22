# Wheel Recipes

Turn a pinned upstream release into a wheel that installs a native command or a complete SDK. You can verify the wheel against the original archive before installing it. A generated command runs without Wheel Recipes.

Build locally from a reviewed recipe. The [release workflow](docs/publishing.md) stages changed recipes on TestPyPI once configured and promotes individual versions by tag. Check the publisher before trusting any package name.

> **Optional verification.** The generated wheels are unofficial redistributions. A normal `pip` or `uv` install skips the comparison with the official archive. To check the entire wheel against that archive, [run `wheel-recipes verify` before installing](docs/security.md).

## Quick start

Run these commands from the project root using an installed Python 3.11 or newer. This example builds GitHub CLI for an Intel Mac running macOS 13 or later. Choose another tag from [the recipe](recipes/gh/recipe.py) for a different target.

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python .
.venv/bin/wheel-recipes build recipes/gh \
  --platform macosx_13_0_x86_64 --out-dir dist/cli
```

Recipes are Python programs with the permissions of the builder. Review them before use. [Building and verifying a command](docs/recipes.md) covers the trust inputs and installation by hash.

| Recipe | Output | Targets |
|---|---|---|
| [GitHub CLI](recipes/gh/README.md) | `gh` | macOS, Linux, Windows |
| [rclone](recipes/rclone/README.md) | `rclone`, with the upstream OpenPGP-signed checksum list | macOS, Linux, Windows |
| [Go](recipes/go/README.md) | `go`, `gofmt` and the SDK | macOS, Linux |
| [Lean 4](recipes/lean/README.md) | `lean`, `lake`, `leanc`, `leanchecker`, `leanmake` and the SDK | macOS, Linux |
| [Gum](recipes/gum/README.md) | `gum`, with a signed checksum list for verification | macOS, Linux, Windows |

Each directory in [recipes/](recipes/) contains a `recipe.py` and a package `README.md`. The table links to the build, verification and cleanup instructions for each project.

## Disposable environments

The current recipes put tool settings, caches and temporary files under `<venv>/var/wheel-recipes/<distribution>/` by default. Each package includes a cleanup command. Run `local-gh-clean` to preview a cleanup or `local-gh-clean --apply` to remove caches and temporary files. Use `--all` only if you intend to remove the private configuration too.

[Storage and cleanup](docs/storage.md) covers external files, OS credentials and project outputs. Consult each package's README before deleting the environment. The launcher changes the child process's home. Use `WHEEL_RECIPES_USE_SYSTEM=1` for one invocation with ordinary storage.

## Python compatibility

Recipes use the upstream archive that best fits the tool. A smaller download can justify an optional decoder in the build and verification environment. [Adding an archive format](docs/development.md#adding-an-archive-format) explains how to support new inputs as recipes need them.

- **Generator and verifier** — Python 3.11 or later. Commands and SDKs accept gzip and Zstandard tar archives. Commands also accept ZIP.
- **Zstandard inputs such as Lean** — On Python 3.11–3.13 install `uv pip install --python .venv/bin/python '.[zstd]'`. Python 3.14 and newer use [`compression.zstd`](https://docs.python.org/3/library/compression.zstd.html) when available.
- **Generated wheels** — The native programs have their own platform requirements. The bundled launchers use the Python 3.9+ standard library in a virtual environment. The generator's Python version and optional decompressor are not dependencies of the installed tools.

## Guides

- [Verify a wheel before installing it and understand the trust assumptions](docs/security.md)
- [Write recipes, build and verify command wheels](docs/recipes.md)
- [Understand storage and cleanup](docs/storage.md)
- [Publish changed recipes](docs/publishing.md)
- [Compare the third-party GitHub CLI package with upstream](examples/README.md)
- [Run the tests and static checks](docs/development.md)

The [filesystem study](notes/filesystem-observation.md) compares ways to discover runtime files. The [threat model](notes/threat-model.md) maps supply chain attacks to current safeguards and recommended changes. [Research, design decisions and historical measurements](notes/README.md) live separately from these guides.
