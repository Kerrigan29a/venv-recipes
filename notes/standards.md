# Packaging standards and manager releases

Reviewed 21–22 December 2026 · [Verification guide](../docs/security.md)

Each tool has one universal [wheel](https://packaging.python.org/en/latest/specifications/binary-distribution-format/). Its Python entry points select and verify an upstream release inside the virtual environment. Package metadata describes the manager and its decoder dependencies. A separate SDK lock records an exact upstream installation, including the host, archive digest and measured receipt.

## Possible generator improvements

| Standard | Potential use |
|---|---|
| [PEP 794 and Core Metadata 2.5](https://packaging.python.org/en/latest/specifications/core-metadata/#import-name-multiple-use) | The generated manager has a private Python module. Review declaring it if adopting metadata 2.5. Current wheels use metadata 2.4. |
| [PEP 770](https://peps.python.org/pep-0770/) | Store standardized software inventories such as CycloneDX or SPDX in `.dist-info/sboms/`. Keep `upstream.json` separate. Inventory and authentication are independent. |
| [PEP 740](https://peps.python.org/pep-0740/) and [PyPI's security model](https://docs.pypi.org/attestations/security-model/) | Bind the wheel digest to a publisher. The redistributor's identity alone cannot authenticate the original build. Keep the upstream verification step. |
| [PEP 815](https://peps.python.org/pep-0815/) | Avoid deprecated `RECORD.jws` and `RECORD.p7s` signatures. Retain the `RECORD` inventory. |
| [PEP 751](https://peps.python.org/pep-0751/) | Export a lock of approved wheels, optionally recording publisher identities. A lock on a downloader does not cover arbitrary subsequent downloads. |

## Where the boundary falls

[External dependencies](https://packaging.python.org/en/latest/specifications/core-metadata/#requires-external-multiple-use) describe requirements outside Python. A metadata field alone cannot implement release discovery, download recovery, activation or cleanup. Those belong to the installed manager. See [the security review](threat-model.md) for what each digest covers.
