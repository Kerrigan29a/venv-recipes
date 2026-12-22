# Wheel Recipes

Turn a pinned upstream release into a wheel that installs a native command or a complete SDK. You can verify the wheel against the original archive before installing it. A generated command runs without Wheel Recipes.

Build locally from a reviewed recipe. When a pull request merges into `main`, the [release workflow](docs/publishing.md) stages changed recipes on TestPyPI and checks every wheel digest before promoting the same files to PyPI. Check the publisher before trusting any package name.

> **Optional verification.** The generated wheels are unofficial redistributions. A normal `pip` or `uv` install skips the comparison with the official archive. To check the entire wheel against that archive, [run `wheel-recipes verify` before installing](docs/security.md).

## Quick start

Choose a tool from the [recipe catalog](recipes/README.md). Its README has a complete build and verification example. Set `PROJECT` to the recipe directory name and `PLATFORM` to a platform tag from its `targets`. Run these commands from the project root using an installed Python 3.11 or newer.

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python .
.venv/bin/wheel-recipes build "recipes/${PROJECT:?}" \
  --platform "${PLATFORM:?}" --out-dir "dist/$PROJECT"
```

Recipes are Python programs with the permissions of the builder. Review them before use. [Building and verifying a command](docs/recipes.md) covers the trust inputs and installation by hash.

Each project keeps its definition in `recipes/<project>/recipe.py` and its build, verification and cleanup instructions in the adjacent `README.md`. Declare command names and [runtime settings](docs/recipes.md#runtime-settings) in the recipe. For custom behavior, a recipe can include a [Python plugin](docs/recipes.md#optional-plugin). Verify the runtime digest separately from the upstream archive.

## Disposable environments

The current recipes put tool settings, caches and temporary files under `<venv>/var/wheel-recipes/<distribution>/` by default. Run `<distribution>-clean` to preview a cleanup or add `--apply` to remove caches and temporary files. Use `--all` only if you intend to remove the private configuration too.

[Storage and cleanup](docs/storage.md) covers external files, OS credentials and project outputs. Consult each package's README before deleting the environment. The launcher changes the child process's home. Use `WHEEL_RECIPES_USE_SYSTEM=1` for one invocation with ordinary storage.

## Python compatibility

Recipes use the upstream archive that best fits the tool. A smaller download can justify an optional decoder in the build and verification environment. [Adding an archive format](docs/development.md#adding-an-archive-format) explains how to support new inputs as recipes need them.

- **Generator and verifier** — Python 3.11 or later. Commands and SDKs accept gzip and Zstandard tar archives. Commands also accept ZIP.
- **Zstandard inputs** — On Python 3.11–3.13 install `uv pip install --python .venv/bin/python '.[zstd]'`. Python 3.14 and newer use [`compression.zstd`](https://docs.python.org/3/library/compression.zstd.html) when available.
- **Generated wheels** — The native programs have their own platform requirements. The bundled launchers use the Python 3.9+ standard library in a virtual environment. The generator's Python version and optional decompressor are not dependencies of the installed tools.

## Guides

- [Verify a wheel before installing it and understand the trust assumptions](docs/security.md)
- [Write recipes, build and verify command wheels](docs/recipes.md)
- [Understand storage and cleanup](docs/storage.md)
- [Publish changed recipes](docs/publishing.md)
- [Run the tests and static checks](docs/development.md)

The [filesystem study](notes/filesystem-observation.md) compares ways to discover runtime files. The [threat model](notes/threat-model.md) maps supply chain attacks to current safeguards and recommended changes. [Research, design decisions and historical measurements](notes/README.md) live separately from these guides.
