# Design decisions

## 21 December 2026 — Python support

Engine 0.2.0 ran on Python 3.9 for ZIP and gzip archives. The original implementation used `str.removeprefix` and `str.removesuffix`, both available in 3.9. Its Lean recipe required Python 3.14 to decode Zstandard. The published [CPython lifecycle](https://devguide.python.org/versions/) puts the end of security support for 3.9 in October 2025 and for 3.10 in October 2026. A program processing remote archives benefits from a maintained runtime. Python 3.11 is the oldest supported CPython line at this review date, with security fixes scheduled through October 2027.

Engine 0.3.0 targets Python 3.11 across the project metadata and checkers. It keeps ZIP and gzip handling dependency-free. The optional `zstd` extra installs [backports.zstd 1.9.0](https://pypi.org/project/backports.zstd/1.9.0/) before Python 3.14. Where [`compression.zstd`](https://docs.python.org/3/library/compression.zstd.html) is available in the standard library, the engine uses it. A user who wants no third-party decompressor can build Lean on 3.14 or newer. The archive must pass the pinned hash check before decompression.

The native packages have a separate compatibility policy. They use `py3-none-PLATFORM` and execute a binary directly or through a POSIX launcher. They do not import the generator or inherit its Python floor. Previously built SDK wheels were installed in a Python 3.9 environment during the original tests. That result applies to installation of those specific files.

## Static analysis and testing

Use Ruff with rules E4, E7, E9, F and I, double quotes and 88 columns. ty handles fast feedback and reports uncertain imports, attributes and references. In the full check, warnings fail the command. mypy checks complete function signatures, generic arguments, return types, equality and unreachable code. The four source areas are the engine, recipes, release scripts and tests. The package ships `py.typed` so a consumer's checker can use the DSL annotations.

Keep development tools in the `dev` group. They are unnecessary for running the generator or the packaged commands. Use the same minimum Python target for all three checkers and separate runs for newer interpreter behavior.

## Distribution and version policy

Use one common generator, one distribution per upstream release family and one wheel per platform. Group commands that share resources and release together. Keep reviewed historical versions available. A packaging revision can use `.postN`. Two environments can select different versions without changing global shell state.

| Design | What a user can pin | Tradeoff |
|---|---|---|
| One download manager on PyPI | Manager and its Python dependencies | Requires a separate SDK catalog, artifact verification, installation state and cleanup |
| Separate bundled wheels | Exact command or SDK version and full wheel hash | Requires storage, redistribution rights and testing across platforms |
| A common generator producing separate wheels | Both the build tool and final wheel, independently | Requires maintenance of shared code and reviewed recipes |

The current implementation uses the third approach. A version manager can make sense for multiple simultaneous versions, restricted redistribution or large tools. For Lean, the [static index experiment](standards.md) retains installation and removal under the Python installer.
