# Project notes

This directory holds dated research, decisions and experimental results. For current instructions use the [project README](../README.md) and [development guide](../docs/development.md).

| Note | Scope |
|---|---|
| [File integrity](file-integrity.md) | External verification, thread counts, the GIL and inventory formats |
| [Finding runtime writes](filesystem-observation.md) | Source review, directory snapshots, OS tracing, a measured comparison and cleanup decisions |
| [Threat model](threat-model.md) | Supply chain threats, current safeguards, remaining risks, priorities and verification results |
| [Downloader security](downloader-security.md) | Separate checks for the Python wheel, first-use SDK download, installation and later launches |
| [Native package research](research.md) | Package contents, version managers, cleanup and trust boundaries |
| [Packaging standards](standards.md) | Alternatives for large SDKs, a static index and a pylock experiment |
| [SDK compression](compression.md) | Lean archive choices, wheel installer compatibility and an XZ benchmark |
| [Verification measurements](verification.md) | Artifact hashes, signatures and platform coverage for the original builds |
| [Design decisions](decisions.md) | Python support, optional dependencies, checks and release policy |
