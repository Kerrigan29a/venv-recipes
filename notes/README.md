# Project notes

This directory holds dated research, decisions and experimental results. For current instructions use the [project README](../README.md) and [development guide](../docs/development.md).

| Note | Scope |
|---|---|
| [Manager interface review](manager-interface.md) | First use, command choices, offline operation, integrity, storage and cleanup safety |
| [ansi-footer 0.8.0rc1](ansi-footer-0.8.0rc1.md) | Native file ETA, measured errors and release wheel verification |
| [ansi-footer 0.7.0rc1](ansi-footer-0.7.0rc1.md) | Explicit task starts, native pending markers and application-supplied estimates |
| [ansi-footer 59ed261 and dbdd1ec](ansi-footer-59ed261.md) | Reproducible wheels, real gh and Lean runs, file estimates and transfer rates |
| [Public ansi-footer 0.5.0](ansi-footer-0.5.0.md) | Published wheel identity, automatic refresh, terminal ownership and the manager display |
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
