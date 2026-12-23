# Design decisions

## 21 December 2026 — Python support

Engine 0.2.0 ran on Python 3.9 for ZIP and gzip archives. The original implementation used `str.removeprefix` and `str.removesuffix`, both available in 3.9. Its Lean recipe required Python 3.14 to decode Zstandard. The published [CPython lifecycle](https://devguide.python.org/versions/) puts the end of security support for 3.9 in October 2025 and for 3.10 in October 2026. A program processing remote archives benefits from a maintained runtime. Python 3.11 is the oldest supported CPython line at this review date, with security fixes scheduled through October 2027.

Engine 0.3.0 targets Python 3.11 across the project metadata and checkers. It keeps ZIP and gzip handling dependency-free. The optional `zstd` extra installs [backports.zstd 1.9.0](https://pypi.org/project/backports.zstd/1.9.0/) before Python 3.14. Where [`compression.zstd`](https://docs.python.org/3/library/compression.zstd.html) is available in the standard library, the engine uses it. A user who wants no third-party decompressor can read Zstandard archives on 3.14 or newer. The archive must pass the pinned hash check before decompression.

Generated managers support Python 3.9 and newer. They carry the launcher and release policy they need. The generator and its development dependencies stay out of the installation. CI uses a separate interpreter to test the oldest supported runtime.

## Static analysis and testing

Use Ruff with rules E4, E7, E9, F and I, double quotes and 88 columns. ty handles fast feedback and reports uncertain imports, attributes and references. In the full check, warnings fail the command. mypy checks complete function signatures, generic arguments, return types, equality and unreachable code. The four source areas are the engine, recipes, release scripts and tests. The package ships `py.typed` so a consumer's checker can use the DSL annotations.

Keep development tools in the `dev` group. They are unnecessary for running the generator or the packaged commands. Use the same minimum Python target for all three checkers and separate runs for newer interpreter behavior.

## 22 December 2026 — Managers inside virtual environments

**One distribution per upstream release family** still fits. The primary unit of installation is the virtual environment. One project can keep a selected SDK while another selects a different one. A global manager would add a shared registry, shared update policy and ownership questions when deleting one environment. Shipping several commands together still makes sense when they come from the same upstream release and share libraries.

The generator emits one `py3-none-any` wheel per manager release. A new upstream release following the same policy requires no package upload. First use selects stable unless a version or lock was chosen explicitly. After that, only an explicit selection changes the active version. A fresh environment can use an approved SDK lock to avoid discovery entirely.

The [complexity review](complexity.md) led to a single manifest format and a single archive reader for measurement and installation. Reproduce earlier releases from their reviewed Git revision. The generator rejects other formats. The catalog retains platform identifiers in existing locks so SDKs survive a manager upgrade. New Linux targets declare any actual glibc requirement separately.

The recipe contains the upstream repository, permitted redirects, per-host templates, command set, known naming exceptions, runtime settings and optional plugin. The engine owns release parsing, path validation, bounded transfers, hashing, activation and verification. Support another provider by adding a reviewed discovery and verification policy, with tests for that provider's release evidence. Avoid treating an arbitrary URL or script in release metadata as an instruction to fetch or run code.

There are separate trust decisions for the manager wheel and the selected SDK. The first can be reviewed and reproduced before installation. The second can be pinned independently. A later upgrade of the Python package should never silently approve a new SDK. See [manager security](threat-model.md) for what an external lock adds.

## 23 December 2026 — Progress and release evidence

Managers starting with 0.3.0 declare `ansi-footer==0.5.0`. The reviewed wheel in [the renderer build](https://github.com/Kerrigan29a/py_ansi_footer/actions/runs/51192365581) has SHA-256 `82fb717142bc4ad11d7f0569b2e4f1ef34bd87f0658140f7b68d1b9188d09c42`. All 23 package files matched [the source revision](https://github.com/Kerrigan29a/py_ansi_footer/tree/6f2c35a21ad92098590a3d2cbf73929f9a81e9c5). The TestPyPI build `0.5.0.dev2` had the same package files apart from the development version string. Keep its distinct artifact out of stable requirements. Verify the public release against the reviewed bytes before staging the managers.

The standalone requirements files also pin the [universal wcwidth 0.8.5 wheel](https://pypi.org/project/wcwidth/0.8.5/#files). It satisfies the renderer’s declared range and lets all supported platforms share one approved file. Normal installation by name can resolve another compatible version. The generator and verifier keep their independent dependency set.

The [terminal progress study](terminal-progress.md) compares layouts and explains how to report progress and throughput across retries.

The [second complexity review](complexity-0.2.md) describes the checks retained during first launch, which choices stay with the generator and why verification retries should be independent of upload retries.
