# Distribution options for large SDKs

Review and local experiment, 21 December 2026 · [SDK instructions](../docs/recipes.md#sdks)

## Why the complete wheel is still useful

Python's [active distribution formats](https://packaging.python.org/en/latest/specifications/) are source distributions and wheels. The [wheel installation procedure](https://packaging.python.org/en/latest/specifications/binary-distribution-format/) describes unpacking and placing files. There is no general post-install script hook.

The Lean 4.37.1 Intel Mac wheel measured 985,284,067 bytes. The upstream tar.zst alone was 700,290,143 bytes. [PyPI's default quotas](https://docs.pypi.org/project-management/storage-limits/) are 100 MB per file and 10 GB per project, or 200 MB and 20 GB for organization-owned projects. Increases can be requested. At about 1 GB per target, four targets per version would also use up the project quota quickly.

[PEP 759](https://peps.python.org/pep-0759/) proposed a `.rim` file to register externally hosted wheels on PyPI. The authors withdrew it in January 2025. The [direct reference specification](https://packaging.python.org/en/latest/specifications/version-specifiers/#direct-references) discourages public indexes from accepting distributions that depend on direct URLs. An end user can still install a wheel by URL with a digest.

## Static distribution plan

1. Build and verify each wheel against independently approved upstream bytes. Keep the [verification record](verification.md).
2. If redistribution is permitted, host the files on a server or in [GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases), which supports individual files under 2 GiB. Both measured Lean wheels fit.
3. Publish a static [Simple Repository API](https://packaging.python.org/en/latest/specifications/simple-repository-api/) catalog, for example on GitHub Pages. Include a root and a page per normalized distribution name with wheel links and `#sha256=…` fragments. The files can live on another domain. [PEP 503](https://peps.python.org/pep-0503/) specifies the HTML interface. [PEP 691](https://peps.python.org/pep-0691/) adds JSON.
4. Serve the original wheel `METADATA` alongside each wheel with suffix `.metadata`, as covered by [PEP 658](https://peps.python.org/pep-0658/) and [PEP 714](https://peps.python.org/pep-0714/). Use `data-core-metadata` to declare its hash. The Lean metadata was 382 bytes. A compatible resolver can inspect it before downloading the whole SDK.
5. Record approved files in a [PEP 751 lock](https://packaging.python.org/en/latest/specifications/pylock-toml/). It can contain multiple platforms, URLs or relative paths and per-file hashes. Distribute the lock through a trusted channel. A compromised index can otherwise replace the hash along with the file.

A separate catalog allows installation by name with an extra option. The names remain absent from PyPI search. For projects combining PyPI with a private catalog, [uv can associate a particular package with an explicit index](https://docs.astral.sh/uv/concepts/indexes/) using `tool.uv.sources` and `explicit = true`. That selection policy is uv-specific.

## Intel Mac experiment

The original workspace includes two verified wheels, a [static HTML index](../dist/sdk/simple/index.html), two `.whl.metadata` files and a [sample lock](../dist/sdk/pylock.macos-intel.toml). The [hash-pinned requirements file](../dist/sdk/macos-intel.txt) remains available. These local artifacts under `dist/sdk/` are outside version control. The experiment involved no public uploads or persistent index configuration.

From the project root, choose a fresh environment. The dry run resolves names. The installation then uses the lock directly.

```bash
uv --no-config --offline --no-cache --no-python-downloads venv --python /usr/bin/python3 .venv-sdk

uv --no-config --offline --no-cache pip install --python .venv-sdk/bin/python \
  --default-index "file://$PWD/dist/sdk/simple/" --only-binary :all: \
  --dry-run local-lean==4.37.1 local-go==1.27.5

uv --no-config --offline --no-cache pip install --python .venv-sdk/bin/python \
  --no-index --require-hashes -r dist/sdk/pylock.macos-intel.toml

.venv-sdk/bin/lean --version
.venv-sdk/bin/lake --version
.venv-sdk/bin/go version
```

To install Lean alone by name, omit `--dry-run` and `local-go==1.27.5` in the second command and skip the third.

**Results with uv 0.14.0 and Python 3.9.6.** Both names resolved. `uv pip compile --generate-hashes` produced a lock with absolute local URLs. Replacing those with relative `packages.wheels.path` values while retaining the digests made it portable. Both wheels installed without network access. Lean 4.37.1, Lake and Go 1.27.5 ran successfully. In a separate environment, changing one digit in the expected Go hash caused uv to reject the file before installing the command. The lock format is approved, although this uv version reported experimental support. HTTPS hosting was not tested.

## Possible generator improvements

| Standard | Potential use |
|---|---|
| [PEP 794 and Core Metadata 2.5](https://packaging.python.org/en/latest/specifications/core-metadata/#import-name-multiple-use) | Declare an empty `Import-Name:` when a wheel provides no importable Python names. Omitting the field leaves the answer unknown. Current native wheels use metadata 2.4. |
| [PEP 770](https://peps.python.org/pep-0770/) | Store standardized software inventories such as CycloneDX or SPDX in `.dist-info/sboms/`. Keep `upstream.json` separate. Inventory and authentication are independent. |
| [PEP 740](https://peps.python.org/pep-0740/) and [PyPI's security model](https://docs.pypi.org/attestations/security-model/) | Bind the wheel digest to a publisher. The redistributor's identity alone cannot authenticate the original build. Keep the upstream verification step. A separate index needs to serve its own evidence. |
| [PEP 815](https://peps.python.org/pep-0815/) | Avoid deprecated `RECORD.jws` and `RECORD.p7s` signatures. Retain the `RECORD` inventory. |
| [PEP 751](https://peps.python.org/pep-0751/) | Export a lock of approved wheels, optionally recording publisher identities. A lock on a downloader does not cover arbitrary subsequent downloads. |

## Other proposals reviewed

| Proposal | Status and relevance at review time |
|---|---|
| [PEP 491](https://peps.python.org/pep-0491/) and [PEP 777](https://peps.python.org/pep-0777/) | Wheel 1.9 was deferred. PEP 777 is a draft about transitioning between revisions. Neither provides a deployed successor to wheel 1.0. |
| [PEP 778](https://peps.python.org/pep-0778/) | Deferred. Symlinks could avoid 13 library copies for Linux x86-64. The Intel Mac SDK had no links. |
| [PEP 817](https://peps.python.org/pep-0817/) and [PEP 825](https://peps.python.org/pep-0825/) | Draft and provisional acceptance respectively. Variants add compatibility criteria. Ordinary platform tags suffice here. |
| [PEP 711, PyBI](https://peps.python.org/pep-0711/) | Draft for prebuilt Python interpreters. Its scope excludes general SDKs. |
| [PEP 725](https://peps.python.org/pep-0725/) and [PEP 804](https://peps.python.org/pep-0804/) | Draft external dependencies and deferred name mapping proposal. The existing [`Requires-External`](https://packaging.python.org/en/latest/specifications/core-metadata/#requires-external-multiple-use) is informational. These specifications do not cause uv to install an external SDK. |

A small PyPI downloader remains an option if a public PyPI name is essential and the quotas cannot be raised. It would need separate verification of its own wheel and the downloaded SDK, safe extraction and its own file inventory for cleanup.
