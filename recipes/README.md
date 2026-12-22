# Recipes

Each directory contains a trusted Python recipe, its package README and any local tests, examples or runtime plugin. Follow the [recipe guide](../docs/recipes.md) to add another project. Review any [plugin](../docs/recipes.md#optional-plugin) before use.

| Project | Distribution | Contents | Build targets |
|---|---|---|---|
| [GitHub CLI](gh/README.md) | `local-gh` | `gh` · [Provenance example](gh/examples/README.md) | macOS, Linux, Windows |
| [Go](go/README.md) | `local-go` | Go SDK and `gofmt` | macOS, Linux |
| [Gum](gum/README.md) | `local-gum` | `gum` and a signed checksum list | macOS, Linux, Windows |
| [Lean 4](lean/README.md) | `local-lean` | Lean SDK, Lake and [project cleanup](lean/plugin.py) | macOS, Linux (local builds only) |
| [rclone](rclone/README.md) | `local-rclone` | `rclone` and an OpenPGP-signed checksum list | macOS, Linux, Windows |

## Automatic releases

All eligible recipes share two [release environments](../docs/publishing.md#one-time-setup-for-automatic-publication), `catalog-testpypi` and `catalog-pypi`. Merge a recipe change into `main` to publish its distribution. The first upload on each index creates that project. Local targets are excluded.

## Optional Trusted Publishing environments

The following bindings and tags apply only to [per-project Trusted Publishing](../docs/publishing.md#optional-per-project-trusted-publishing). The counts exclude local targets. An environment alone does not indicate that a distribution is published.

| Project | TestPyPI environment on branch `main` | PyPI environment | Allowed tag | Wheels |
|---|---|---|---|---|
| `local-gh` | `testpypi-local-gh` | `pypi-local-gh` | `gh-v*` | 6 |
| `local-gum` | `testpypi-local-gum` | `pypi-local-gum` | `gum-v*` | 5 |
| `local-go` | `testpypi-local-go` | `pypi-local-go` | `go-v*` | 2 macOS |
| `local-rclone` | `testpypi-local-rclone` | `pypi-local-rclone` | `rclone-v*` | 6 |

Once all four test publishers are configured, their combined `TESTPYPI_PROJECTS` value is `local-gh,local-go,local-gum,local-rclone`.
