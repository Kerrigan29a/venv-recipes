# Threat model for version managers in virtual environments

22 December 2026 · [Verification guide](../docs/security.md#verify-a-manager) · [Release discovery](../tests/test_releases.py) · [Regression tests](../tests/test_manager.py)

## Scope

One small wheel covers every host. The installer can pin the manager independently of the SDK. It no longer needs a new package release just to discover the next official version. The cost is another network client, an archive parser, mutable installation state and a trust decision that can occur months after installing the Python package.

The manager resolves the upstream stable release on first use and retains that choice. Compromise of the release account **after** the Python package was approved can affect a new environment. The strongest supported workflow is an independently approved Python requirements file plus an independently derived SDK lock. Save each through a separate trusted channel before deploying.

## Trust boundaries

| Stage | What can go wrong | Safeguard | Remaining risk |
|---|---|---|---|
| Release selection | A preview becomes the default, an unexpected origin supplies an asset, or a release is rolled back. | Use the reviewed provider’s stable release rule, reject drafts and prerelease versions as the default, reconstruct the full asset URL from the reviewed policy and keep the selection until the user changes it. Project files cannot silently select an SDK. | The provider can designate an older stable release or replace an asset and digest together. Check release identity, withdrawal status and any independent evidence before approving a lock. |
| Recipe and generator | A change introduces executable code, a new decoder or another provider. | The manifest binds the distribution, provider, naming rules, redirect hosts, launcher settings and plugin digest. A separate verifier regenerates the entire wheel. | Recipes are trusted Python. Review engine, workflow, recipe and lock changes. Reproducibility alone cannot establish that the reviewed code is benign. |
| CI to package indexes | A runner or token publishes different bytes or an extra file. | In the merge workflow a separate runner matches the universal wheel to a hash in Git. Each destination must report the single expected filename and digest. Production requires a matching TestPyPI readback. Upload jobs have no checkout. | The current account tokens can publish across projects. A later unauthorized upload is possible. Index readback detects discrepancies at check time and cannot retract published files. |
| Installer to Python | Name confusion, an altered manager, an unexpected dependency or a source build executes code. | An independently approved requirements file pins the version and accepted wheel hashes. Use a fresh environment, a single trusted index, `--only-binary=:all:` and `--require-hashes`. Prefer a maintained Python build with the required standard library decoder. | Installation by name skips the independent check. A package cannot reliably authenticate itself after installation. The interactive renderer and its text-width library can execute code and need their own approved hashes. |
| Manager to upstream | A mirror, redirect or replaced release changes the payload. | Enforce HTTPS and allowed redirect hosts, bound input size and check a private copy against the required SHA-256 before decompression. Resume by digest, check range offsets and rehash the full archive. Offline archive input also requires a digest. | A service can observe downloads, impose rate limits or become unavailable. A release and a digest served by the same party share its trust boundary. |
| Extraction and activation | Partial files become runnable, an archive escapes the destination or a failed download changes the selection. | Use private staging, an OS lock, member validation, materialized internal file links and size limits. A supplied lock must agree with the receipt. An SDK and its lock are renamed together. Verify the installed files before replacing the active selector. | Parser defects, disk exhaustion and interrupted staging data remain possible. A competing installer can require a retry. |
| Reuse | A modified binary, forged local inventory or replaced library is accepted on later runs. | Every launch compares the receipt to the local lock and rehashes the requested executable. `check --lock` compares the selection with an external lock and checks every SDK file. The [external audit](file-integrity.md) covers the entire environment. | A normal launch skips a full library scan. An attacker can replace both local files and their local reference. A writer controlling the interpreter or launcher can bypass these checks. Files can change between verification and execution. System libraries remain outside the inventory. |
| Native tool and cleanup | An executable, plugin or project script writes outside the environment or uses inherited credentials. | Private storage, explicit cleanup previews, SDK-local command lookup and optional project inventories reduce accidental cross-project access. | A virtual environment provides no OS sandbox. Offline mode controls the manager only. Use OS isolation and remove credentials when evaluating untrusted projects. |

## Which hashes are independent?

1. The **manifest digest** binds the release policy. An independently installed verifier combines that policy with trusted launcher code and a trusted README. It treats candidate plugin bytes as data.
2. The **wheel digest** covers the exact Python package, including generated source and dependency declarations. Keep the approved requirements file at a reviewed commit or in a separately controlled consumer repository. Digests copied from the candidate's own package page share its trust boundary.
3. The **archive digest** comes from release metadata by default. An independent pin can reject replacement of both an asset and its online hash. An exact version alone does not provide that protection.
4. The **receipt digest** binds the archive hash, selected command hashes, file count and a digest over normalized relative paths, content and applicable execute flags. `sdk-lock` derives it from an approved archive. It adds no new evidence about the producer's identity. Exporting a lock from the installed manager records an existing observation.

For reproducible builds, protect both the installer requirements and the SDK lock. Read the latter with `check --lock` before a sensitive operation. A project-supplied lock is itself an input requiring review.

## What if the official download and checksum both change?

| When trust was established | Result |
|---|---|
| We kept a protected digest before the incident | Modified bytes fail the old pin. A surviving approved copy remains usable subject to current security policy. The origin may still prevent new downloads. |
| The first observation comes from a compromised site | A matching digest confirms consistency only. An existing signing policy, an authenticated historical record or an independent rebuild can supply another reference. A second request to the same authority adds little. |
| The authorized build or signing workflow was already compromised | A valid signature can cover a harmful release. Check independently reviewed sources and rebuild where feasible. If the source itself contains the harmful behavior, successful reproduction can preserve it. Hold the release if the required confidence is unavailable. |

## Incidents that inform this assessment

| Published incident | Lesson for Venv Recipes |
|---|---|
| [PyTorch nightly, 2022](https://pytorch.org/blog/compromised-nightly-dependency/) | A package on PyPI shared a name with an intended private dependency. Local files and explicit origin selection address this class of confusion. |
| [XZ Utils, 2024](https://tukaani.org/xz-backdoor/) | Signed release tarballs contained a backdoor. Repackaging an authentic compromised release faithfully can preserve the problem. The incident involved specific software releases, independent of the choice of compression format here. |
| [Ultralytics, 2024](https://blog.pypi.org/posts/2024-12-11-ultralytics-attack-analysis/) | PyPI documented a build cache compromise affecting a legitimate workflow and a later use of an old upload token. Both the build environment and the publication route need controls. |
| [LiteLLM and Telnyx, 2026](https://blog.pypi.org/posts/2026-04-02-incident-report-litellm-telnyx-supply-chain-attack/) | PyPI traced malicious releases to exposed tokens following a dependency compromise. Tools used in CI also belong in the trust model. |

## Priorities for the next rollout

1. **Authenticate publication independently of account tokens.** [GitHub artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations) can bind a wheel digest to a repository and workflow even with a separate token-based upload. Isolate signing from recipe execution and upload credentials. Consumers should check the expected workflow, repository and commit. Evaluate [PyPI attestations](https://docs.pypi.org/attestations/) and [Trusted Publishing](https://docs.pypi.org/trusted-publishers/security-model/) when per-project onboarding is acceptable. The current token workflow emits no PyPI attestations.
2. **Preserve stronger upstream evidence per recipe.** Verify signed checksum lists or provenance against an independently approved signer and repository when available. Check [release immutability](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases). A [GitHub asset digest](https://docs.github.com/en/rest/releases/assets) is a useful integrity pin and does not by itself establish the build identity. Never silently downgrade a declared signature requirement.
3. **Keep the approved lock external to the index.** Review decoder updates and wheel hashes. A separate reviewer or commit approval policy can limit unilateral changes to both code and pins. Test on real supported host families before widening the rollout.
4. **Plan revocation.** Withdraw affected releases, rotate exposed tokens, publish the affected filenames, digests and remediation steps, and update consumer locks. Old locks and offline installations do not learn about withdrawals automatically. A signed freshness policy would require another trust service and explicit offline behavior.

## Incident response

1. Stop promotion and new installs of the affected hashes. Preserve logs, signed evidence, release metadata and both known-good and suspect digests. Investigate mismatches before changing any pins.
2. Identify affected platforms, wheels, environments and CI jobs. Separate download-only exposure from installation, Python startup and execution. If code could have run with secrets, isolate those systems and revoke or rotate exposed credentials from a clean system.
3. Publish a withdrawal through a trusted channel, notify users and report malicious distributions to the hosting service. Rebuild and verify from a clean environment with reviewed inputs and a new package version or revision.
4. Recreate affected environments and caches from approved files. Review effects outside the venv. Re-establish trust in the release channel before resuming updates.

## Validation

The [manager tests](../tests/test_manager.py) cover forged wheel inventories, wrong manifest pins, altered plugins, disallowed origins, first use, offline reuse, truncated inputs, traversal, conflicting locks, simultaneous changes to a command and its receipt, library changes, extra files, redirected paths, and display failures. [Catalog tests](../tests/test_catalog_release.py) simulate index conflicts, unavailable production endpoints, unexpected artifacts and interrupted readbacks. The [portability test](../tests/test_portability.py) installs a fixture wheel in disposable environments. The release workflow measures each current stable archive without running the native code. These checks complement execution tests on actual supported hosts.
