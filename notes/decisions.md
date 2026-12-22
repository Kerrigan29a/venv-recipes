# Design decisions

## 21 December 2026 — Python support

Engine 0.2.0 ran on Python 3.9 for ZIP and gzip archives. The original implementation used `str.removeprefix` and `str.removesuffix`, both available in 3.9. Its Lean recipe required Python 3.14 to decode Zstandard. The published [CPython lifecycle](https://devguide.python.org/versions/) puts the end of security support for 3.9 in October 2025 and for 3.10 in October 2026. A program processing remote archives benefits from a maintained runtime. Python 3.11 is the oldest supported CPython line at this review date, with security fixes scheduled through October 2027.

Engine 0.3.0 targets Python 3.11 across the project metadata and checkers. It keeps ZIP and gzip handling dependency-free. The optional `zstd` extra installs [backports.zstd 1.9.0](https://pypi.org/project/backports.zstd/1.9.0/) before Python 3.14. Where [`compression.zstd`](https://docs.python.org/3/library/compression.zstd.html) is available in the standard library, the engine uses it. A user who wants no third-party decompressor can build Lean on 3.14 or newer. The archive must pass the pinned hash check before decompression.

The native packages have a separate compatibility policy. They use `py3-none-PLATFORM` and execute a binary directly or through a POSIX launcher. They do not import the generator or inherit its Python floor. Previously built SDK wheels were installed in a Python 3.9 environment during the original tests. That result applies to installation of those specific files.

## Static analysis and testing

Use Ruff with rules E4, E7, E9, F and I, double quotes and 88 columns. ty handles fast feedback and reports uncertain imports, attributes and references. In the full check, warnings fail the command. mypy checks complete function signatures, generic arguments, return types, equality and unreachable code. The four source areas are the engine, recipes, release scripts and tests. The package ships `py.typed` so a consumer's checker can use the DSL annotations.

Keep development tools in the `dev` group. They are unnecessary for running the generator or the packaged commands. Use the same minimum Python target for all three checkers and separate runs for newer interpreter behavior.

## 22 December 2026 — Managers inside virtual environments

**One distribution per upstream release family** still fits. The primary unit of installation is the virtual environment. One project can keep a selected SDK while another selects a different one. A global manager would add a shared registry, shared update policy and ownership questions when deleting one environment. Shipping several commands together still makes sense when they come from the same upstream release and share libraries.

The generator now supports two kinds of package.

| Kind | What the Python release identifies | What changes the native version | Storage cost |
|---|---|---|---|
| Bundled tool or SDK | One upstream version and packaging revision | Installing another wheel | Each published platform and revision stores another copy on the index |
| Version manager | One launcher and release discovery policy | First use or an explicit selection inside the environment | One small Python wheel on the index, one extracted copy per selected version in the environment |

Use the manager for the pilot. Keep the existing bundled distributions unchanged until their own providers and release evidence have been evaluated. The pilot treats stable as the producer's [latest full release](https://docs.github.com/en/rest/releases/releases#get-the-latest-release). Switching is explicit after first use. A repository's files cannot change the active version. A fresh environment can use an approved SDK lock to avoid discovery entirely.

The recipe contains the upstream repository, permitted redirects, per-host templates, command set, known naming exceptions, runtime settings and optional plugin. The engine owns release parsing, path validation, bounded transfers, hashing, activation and verification. Support another provider by adding a reviewed discovery and verification policy, with tests for that provider's release evidence. Avoid treating an arbitrary URL or script in release metadata as an instruction to fetch or run code.

There are separate trust decisions for the manager wheel and the selected SDK. The first can be reviewed and reproduced before installation. The second can be pinned independently. A later upgrade of the Python package should never silently approve a new SDK. See [manager security](manager-security.md) for what an external lock adds.
