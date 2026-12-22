# Venv Recipes

Venv Recipes turns precompiled tools and SDKs into Python packages for virtual environments. Each project can have its own versions, settings and caches. Deleting the environment removes the files kept there.

The catalog publishes a small version manager for each tool. On first use it selects the latest stable release for your platform, downloads it from the official project and checks its SHA-256 before extraction. It keeps that version until you ask to change it. New upstream releases that follow the same naming and verification rules need no new wheel.

**[Browse the recipe catalog](recipes/README.md)** for package names, supported platforms and tool-specific instructions. Where PyPI cannot host a wheel, you can [fetch a verified upstream archive or build locally](docs/recipes.md#upstream-archives).

## Install a package

Check the catalog first. Local-only recipes have no supported index installation. Never install a retired package by its former name. Someone else may now control it.

Start in an activated virtual environment. Each project can then use its own version of a tool. Replace `<package>` and `<version>` with the exact distribution name and release from the [catalog](recipes/README.md). Run **one** command for the index you want.

**PyPI** is the default for published releases.

```sh
uv pip install --only-binary=:all: "<package>==<version>"
# or
python -m pip install --only-binary=:all: "<package>==<version>"
```

**TestPyPI** can have a preview while a new project is waiting for publication on PyPI. Confirm the release on [TestPyPI](https://test.pypi.org/) first. Install any dependencies listed in the recipe separately from PyPI, then install only the preview wheel.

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

These packages are unofficial. You can [verify the wheel before installing it](docs/security.md). A normal `pip` or `uv` install skips that comparison. Managers verify the archive SHA-256 before extraction. For repeatable installs, [keep an independently approved SDK lock](docs/security.md#verify-the-sdk).

## Storage and cleanup

Where the tool allows it, its launcher keeps settings, caches and temporary files under `<venv>/var/venv-recipes/<distribution>/`. Deleting the environment removes those files along with the tool. To clear just the caches and temporary files, run `<distribution>-clean` to preview the cleanup, then add `--apply`.

Project outputs, system keychain entries and installer caches can outlive the environment. Each recipe's README describes what the tool can leave behind and how to clean it up safely.

## Contributing

To add a tool or update a release, open a pull request with the [recipe](docs/recipes.md), package README and tests together in `recipes/<project>/`. Describe the official source and verification policy, check redistribution rights and document where the tool writes files.

When a pull request merges into `main`, GitHub Actions builds the changed recipes, verifies the wheels and uploads eligible releases to TestPyPI. It checks every filename and SHA-256 digest there before publishing the same wheels to PyPI. Maintainers can also [stop at TestPyPI and promote a release later](docs/publishing.md#stop-at-testpypi).

## Guides

- [Verify an upstream release and install by hash](docs/security.md)
- [Check an installed environment for changes](docs/security.md#check-an-installed-environment-for-changes)
- [Understand storage and cleanup](docs/storage.md)
- [Define a version manager](docs/recipes.md#sdk-managers)
- [Build a wheel locally](docs/recipes.md#build-locally)
- [Write a recipe or add a plugin](docs/recipes.md)
- [Run tests and static checks](docs/development.md)
- [Release a recipe and recover a partial upload](docs/publishing.md)
- [Run your own catalog with GitHub Actions, TestPyPI and PyPI](docs/own-catalog.md)
- [Explore the research notes and threat model](notes/README.md)
