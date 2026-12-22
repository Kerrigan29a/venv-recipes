# Development

Write code, comments, CLI messages, documentation and research notes in English. Put supported workflows in `docs/`. Keep design tradeoffs, research and dated measurements in `notes/`.

Keep all tool-specific code, documentation and tests in `recipes/<project>/`. The shared engine and release planner work without a catalog. Use synthetic tools for engine tests. The [catalog test loader](../tests/test_catalog.py) includes each recipe's `test_*.py` modules in the normal test command. Test doubles can exercise hooks without downloading a release.

Use an isolated environment. The `dev` dependency group pins the three checkers. Use `uv lock --check` to validate the lock file before running them. The `zstd` extra enables Zstandard archive tests on Python 3.11–3.13. On Python 3.14 and later this extra installs nothing.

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

A published wheel has immutable bytes. The generator reconstructs plain GitHub SDK policies with manifest schema 2. Schema 3 covers single-command layouts, JSON catalogs, release checksum lists, additional archive selectors and manylinux tags. The verifier derives the schema from the approved policy and compares the entire wheel.

The [schema 2 templates](../venv_recipes/_compat/v2/) preserve the earlier Python sources only where the two runtimes differ. Keep them byte-for-byte reproducible. Before changing another shared file, check which public wheels include it. Preserve its previous source for the older schema or plan a new release of every affected manager. Test the generator installed from its own distribution as well as the checkout.

## Adding an archive format

Choose the official asset for each recipe and target based on its verification evidence, contents and download size. Add support for formats as recipes need them. A third-party decoder is fine in the disposable environment used to build or verify a wheel. Document the required extra in the recipe's README.

1. For a new tar compression method, register a reader in [archives.py](../venv_recipes/archives.py). Commands and SDKs share these readers. Load the decoder only when a selected target needs it. Return a stream so large SDKs can be processed incrementally. A different container may need its own member and link handling.
2. If a reader needs a package, review it, declare a pinned extra in [pyproject.toml](../pyproject.toml), update `uv.lock` and document the installation command. A future Brotli recipe could use this approach. Keep the choice of dependency in the trusted engine. Never install packages or import arbitrary modules named by a received wheel.
3. Check that the reader is available before downloading, then verify the pinned archive bytes before decoding. Preserve size limits, path checks and deterministic reconstruction. Cover builds and verification with a small local archive. Test missing dependencies and unrelated targets too.

Bundled wheels carry no decoder dependencies. For managers, declare any required decoder in [the generated metadata](../venv_recipes/manager.py) with exact versions and Python markers. Include its wheel hashes in the reviewed lock. Test first use, offline mode, an altered archive, a forged local receipt and a clean installation on the oldest supported Python.
