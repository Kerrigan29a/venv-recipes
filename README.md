# Venv Recipes

Venv Recipes turns a Python recipe into a small version manager for a precompiled tool or SDK. Each recipe produces **one Python wheel for all supported platforms**. The official project hosts the binaries. Each virtual environment owns its installed versions, settings and caches.

On first use the manager selects the latest stable release for your platform, downloads it from the official project and checks its SHA-256 before extraction. It keeps that version until you ask to change it. New upstream releases that follow the same naming and verification rules need no new wheel.

**[Browse the recipe catalog](recipes/README.md)** for package names, supported systems and installation instructions. Each entry documents where the tool writes files and what cleanup can remove.

## Install a package

Start in an activated virtual environment. Each project can then use its own version of a tool. Replace `<package>` and `<version>` with the exact distribution name and release from the [catalog](recipes/README.md). Run **one** command for the index you want.

**PyPI** is the default for published releases.

```sh
uv pip install --only-binary=:all: "<package>==<version>"
# or
python -m pip install --only-binary=:all: "<package>==<version>"
```

**TestPyPI** can have a preview while a new project is waiting for publication on PyPI. Confirm the release on [TestPyPI](https://test.pypi.org/). Install the dependencies listed in the matching recipe from PyPI, including any required decoder. Then install only the preview wheel from TestPyPI.

```sh
uv --no-config pip install --default-index https://test.pypi.org/simple/ --only-binary=:all: --no-deps "<package>==<version>"
# or
python -m pip install --index-url https://test.pypi.org/simple/ --only-binary=:all: --no-deps "<package>==<version>"
```

[TestPyPI](https://packaging.python.org/en/latest/guides/using-testpypi/) is temporary and independent of PyPI. A name can belong to different people on the two indexes. Keep them separate and check that your installer has no extra indexes configured.

## Choose a version

The package version identifies the manager. Use its distribution name as a command to control the upstream version. You can run the original tool directly to accept the default.

```sh
"<package>" list                 # Show stable releases
"<package>" info                 # Inspect the latest archive URL and SHA-256
"<package>" use "<tool-version>" # Install or switch to an exact release
"<package>" current              # Show the selected version offline
"<package>" check                # Check all files of the selected installation
"<package>" use stable           # Update explicitly
```

Downloads, extraction and file checks show progress on interactive standard error. Use `VENV_RECIPES_PROGRESS=plain` for a text counter or `VENV_RECIPES_PROGRESS=off` for silence. Redirecting standard error disables progress.

These packages are unofficial. You can [verify the wheel before installing it](docs/security.md). A normal `pip` or `uv` install skips that comparison. Managers verify the archive SHA-256 before extraction. For repeatable installs, [keep an independently approved SDK lock](docs/security.md#verify-the-sdk).

## Storage and cleanup

Where the tool allows it, its launcher keeps settings, caches and temporary files under `<venv>/var/venv-recipes/<distribution>/`. Deleting the environment removes those files along with the tool.

**Before deleting the environment**, run `<distribution> clean` for each installed manager. The offline preview shows the size of private files, known project outputs and anything that needs manual review. Add `--apply` to clear caches and temporary files. See [cleanup and limits](docs/storage.md) for full removal, system credentials and installer caches.

## Contributing

To add a tool or update its manager, open a pull request with the [recipe](docs/recipes.md), package README and tests together in `recipes/<project>/`. Describe the official source and verification policy, check redistribution rights and document where the tool writes files.

When a pull request merges into `main`, GitHub Actions builds and verifies the managers whose approved bytes changed, then uploads eligible releases to TestPyPI. It checks every filename and SHA-256 digest there before publishing the same wheels to PyPI. Maintainers can also [stop at TestPyPI and promote a release later](docs/publishing.md#stop-at-testpypi).

## Guides

- [See what changed between releases](CHANGELOG.md)
- [Verify an upstream release and install by hash](docs/security.md)
- [Check an installed environment for changes](docs/security.md#check-an-installed-environment-for-changes)
- [Understand storage and cleanup](docs/storage.md)
- [Write a recipe or add a plugin](docs/recipes.md)
- [Run tests and static checks](docs/development.md)
- [Release a recipe and retry a failed publication](docs/publishing.md)
- [Run your own catalog with GitHub Actions, TestPyPI and PyPI](docs/own-catalog.md)
- [Explore the research notes and threat model](notes/README.md)
