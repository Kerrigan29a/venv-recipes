# Development

Write code, comments, CLI messages, documentation and research notes in English. Put supported workflows in `docs/`. Keep design tradeoffs, research and dated measurements in `notes/`.

Keep all tool-specific code, documentation and tests in `recipes/<project>/`. The shared engine and release planner work without a catalog. Use synthetic tools for engine tests. The [catalog test loader](../tests/test_catalog.py) includes each recipe's `test_*.py` modules in the normal test command. Test doubles can exercise hooks without downloading a release.

Use an isolated environment. The `dev` dependency group pins Ruff, ty, mypy and the public `ansi-footer` release used by the terminal tests. The generator itself has no runtime dependency on the renderer. Use `uv lock --check` to validate the lock file before running them. The `zstd` extra enables Zstandard archive tests on Python 3.11–3.13. On Python 3.14 and later this extra installs nothing.

```bash
uv sync --locked --python 3.11 --extra zstd
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked ty check --error-on-warning
uv run --locked mypy
uv run --locked --extra zstd python -m unittest discover -s tests -v
uv build --out-dir dist/engine
```

Ruff handles formatting, imports and basic correctness. ty checks the editor and command-line view of the project. mypy enforces complete annotations and checks the public recipe API. Both checkers use the package, recipes, CI scripts and tests as their default scope. The three tools target Python 3.11, matching `requires-python`. Run `uv run --locked ruff format .` to apply formatting.

## Required platform checks

Support for macOS, Windows and Linux is required. CI runs on Linux x86-64 and ARM64, macOS Apple silicon and Windows x86-64. Each runner reproduces every public manager wheel from the catalog and compares it with its reviewed hash. It also checks the external inventory and exercises download recovery.

The integration test installs synthetic managers for both a whole SDK and a single command under Python 3.9 and 3.14. A simulated socket timeout triggers a retry. The process then stops partway through a transfer. A second process must request only the remaining bytes, verify the result and install it. To exercise a second installed interpreter locally, set `VENV_RECIPES_TEST_PYTHON` to its absolute path.

Before rolling out a new provider, test real downloads, launchers, verification and cleanup on the supported systems. Cover architectures outside the CI matrix separately. Keep large SDKs out of routine PR tests.

The full suite also exercises command-line verification without running a recipe, corrupted archives and wheels, unsafe paths, SDK links and POSIX launchers. Without a Zstandard implementation the compression round trip is skipped. Test the standard library implementation separately if Python 3.14 is available.

```bash
uv run --locked --python 3.14 python -m unittest discover -s tests -v
uv run --locked --python 3.14 ty check --python-version 3.14 --error-on-warning
uv run --locked --python 3.14 mypy --python-version 3.14
```

Use fresh output directories for integration tests. A build intentionally refuses to overwrite a wheel. To validate a release, install the engine wheel in a separate environment and run the installed command outside the source tree. Check that the source distribution contains the recipes, plugins, release scripts, tests and guides. The source distribution excludes historical research notes and large local SDK artifacts. The engine wheel contains the shared launcher. Each generated package ships only its declared settings and optional plugin alongside the launcher.

## Reproduce earlier manager builds

Use the **reviewed Git revision for the release**. It fixes the entire generator, the Python runtime copied into the manager, the recipe, README, plugin and approved hash. Keep the revision with the release record. Unpack it in a separate directory and run its own build and verification instructions. No archived Python templates or runtime selection by feature are needed in the current generator.

The [0.2.0 catalog snapshot](https://github.com/Kerrigan29a/venv-recipes/tree/9b724bc497aef9ee7116e9111e59a343739abdc0) reproduces the four manager wheels before the default progress dependency. Use its own README files and approved hashes.

The [0.1.0 catalog snapshot](https://github.com/Kerrigan29a/venv-recipes/tree/71525c149a7469259f235c3ebb3d0a2a2ada0fd5) reproduces the four original TestPyPI wheels. Its build command used an explicit manager switch. Its [recipe guide](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/docs/recipes.md#build-the-manager) and requirements files belong together. The current generator accepts the current manifest format only. Never use a candidate wheel as a source of trusted runtime code.

A shared runtime edit can change every wheel, even when a recipe and its manifest are unchanged. Compare the rebuilt bytes with the base commit and record a new manager version or packaging revision and hash for each changed release. A documentation edit outside the wheel has no such effect. See [release planning](publishing.md#prepare-the-pull-request).

## Adding an archive format

Choose the official asset for each recipe and target based on its verification evidence, contents and download size. Add support for formats as recipes need them. A third-party decoder is fine in the disposable environment used to inspect an archive. Document the required extra in the recipe's README.

1. For a new tar compression method, register a reader in [archives.py](../venv_recipes/archives.py). Commands and SDKs share these readers. Load the decoder only when a selected target needs it. Return a stream so large SDKs can be processed incrementally. A different container may need its own member and link handling.
2. If a reader needs a package, review it, declare a pinned extra in [pyproject.toml](../pyproject.toml), update `uv.lock` and document the installation command. A future Brotli recipe could use this approach. Keep the choice of dependency in the trusted engine. Never install packages or import arbitrary modules named by a received wheel.
3. Check that the reader is available before downloading, then verify the pinned archive bytes before decoding. Preserve size limits, path checks and deterministic reconstruction. Test both measurement and installation with the same small local archive. Test missing dependencies and unrelated targets too.

Declare any required decoder in [the generated metadata](../venv_recipes/manager.py) with exact versions and Python markers. Include its wheel hashes in the reviewed lock. Test first use, offline mode, an altered archive, a forged local receipt and a clean installation on the oldest supported Python.
