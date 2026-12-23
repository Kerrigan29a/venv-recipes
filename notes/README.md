# Project notes

This directory holds dated research, decisions and experimental results. For current instructions use the [project README](../README.md) and [development guide](../docs/development.md).

| Note | Scope |
|---|---|
| [Terminal progress](terminal-progress.md) | Three layouts, the ansi-footer examples and the effect of retries on percentages and time estimates |
| [Complexity after the switch to managers](complexity-0.2.md) | Repeated verification, command ownership, package inputs and release recovery in 0.2.0 |
| [First complexity review](complexity.md) | Measured coupling before the move to manager-only releases and the outcome of the review |
| [File integrity](file-integrity.md) | External verification, thread counts, the GIL and inventory formats |
| [Finding runtime writes](filesystem-observation.md) | Source review, directory snapshots, OS tracing, a measured comparison and cleanup decisions |
| [Threat model](threat-model.md) | Supply chain threats, current safeguards, remaining risks, priorities and verification results |
| [Native package research](research.md) | Package contents, version managers, cleanup and trust boundaries |
| [Packaging standards](standards.md) | How package metadata, locks and attestations apply to managers |
| [SDK compression](compression.md) | Upstream archive choices and an XZ benchmark |
| [Design decisions](decisions.md) | Python support, optional dependencies, checks and release policy |
