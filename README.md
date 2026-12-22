# Wheel Recipes

Wheel Recipes turns precompiled command-line tools and SDKs into Python packages for PyPI. Each recipe pins an upstream release, its official downloads and their checksums. A package can ship native wheels or one small Python downloader that fetches the right SDK on first use.

**[Browse the recipe catalog](recipes/README.md)** for package names, supported platforms and tool-specific instructions. Where PyPI cannot host a wheel, you can [fetch a verified upstream archive or build locally](docs/recipes.md#upstream-archives).

## One virtual environment per project

Use `uv` or `pip` to install a published tool directly into a project's virtual environment. For example, two projects can use different versions of the same compiler. Activating each environment puts the corresponding compiler on your `PATH`.

These packages are unofficial. You can [verify the wheel before installing it](docs/security.md). A normal `pip` or `uv` install skips that comparison. Downloaders also check the SDK archive against its pinned SHA-256 before extraction.

## Storage and cleanup

Where the tool allows it, its launcher keeps settings, caches and temporary files under `<venv>/var/wheel-recipes/<distribution>/`. Deleting the environment removes those files along with the tool. To clear just the caches and temporary files, run `<distribution>-clean` to preview the cleanup, then add `--apply`.

Project outputs, system keychain entries and installer caches can outlive the environment. Each recipe's README describes what the tool can leave behind and how to clean it up safely.

## Contributing

To add a tool or update a release, open a pull request with the [recipe](docs/recipes.md), package README and tests together in `recipes/<project>/`. Include the official download links and checksums, check redistribution rights and document where the tool writes files.

When a pull request merges into `main`, GitHub Actions builds the changed recipes, verifies the wheels and uploads eligible releases to TestPyPI. It checks every filename and SHA-256 digest there before publishing the same wheels to PyPI.

## Guides

- [Verify an upstream release and install by hash](docs/security.md)
- [Understand storage and cleanup](docs/storage.md)
- [Build a wheel locally](docs/recipes.md#build-locally)
- [Write a recipe or add a plugin](docs/recipes.md)
- [Run tests and static checks](docs/development.md)
- [Release a recipe and recover a partial upload](docs/publishing.md)
- [Run your own catalog with GitHub Actions, TestPyPI and PyPI](docs/own-catalog.md)
- [Explore the research notes and threat model](notes/README.md)
