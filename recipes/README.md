# Recipes

Each directory contains a trusted Python recipe, its package README and any local tests, examples or runtime plugin. Follow the [recipe guide](../docs/recipes.md) to add another project. Review any [plugin](../docs/recipes.md#optional-plugin) before use.

| Project | Distribution | Contents | Build targets |
|---|---|---|---|
| [GitHub CLI](gh/README.md) | `local-gh` | `gh` · [Provenance example](gh/examples/README.md) | macOS, Linux, Windows |
| [Go](go/README.md) | `local-go` | Go SDK and `gofmt` | macOS, Linux |
| [Gum](gum/README.md) | `local-gum` | `gum` and a signed checksum list | macOS, Linux, Windows |
| [Lean 4](lean/README.md) | `local-lean` | Lean SDK, Lake and [project cleanup](lean/plugin.py) | macOS, Linux (local builds only) |
| [rclone](rclone/README.md) | `local-rclone` | `rclone` and an OpenPGP-signed checksum list | macOS, Linux, Windows |

## Release environments

Follow the [publishing guide](../docs/publishing.md) to configure publishers separately on both indexes. The counts below exclude local targets. Environment names alone do not indicate that a distribution is published.

| Project | TestPyPI environment on branch `main` | PyPI environment | Allowed tag | Wheels |
|---|---|---|---|---|
| `local-gh` | `testpypi-local-gh` | `pypi-local-gh` | `gh-v*` | 6 |
| `local-gum` | `testpypi-local-gum` | `pypi-local-gum` | `gum-v*` | 5 |
| `local-go` | `testpypi-local-go` | `pypi-local-go` | `go-v*` | 2 macOS |
| `local-rclone` | `testpypi-local-rclone` | `pypi-local-rclone` | `rclone-v*` | 6 |

Once all four test publishers are configured, their combined `TESTPYPI_PROJECTS` value is `local-gh,local-go,local-gum,local-rclone`.
