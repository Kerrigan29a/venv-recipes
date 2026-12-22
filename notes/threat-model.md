# Threat model for distributing native tools as wheels

21 December 2026 · [Verification guide](../docs/security.md) · [Test evidence](#evidence-from-this-review) · [Priorities](#what-to-change-first)

**Update, 22 December 2026.** This review describes bundled wheels. See the [downloader review](downloader-security.md) for the pilot and [publishing guide](../docs/publishing.md) for the current merge workflow.

## Decision

**Keep the per-tool wheels and make upstream verification optional for users.** Maintainers check pinned inputs during the build and document the evidence. Users can install normally or independently check the wrapper, SDK and metadata before any packaged program runs. A downloader or version manager would need to offer equivalent checks for later downloads and updates.

The [wheel installation procedure](https://packaging.python.org/en/latest/specifications/binary-distribution-format/) provides no standard hook for a package to request an external verification command. Put a short notice and instructions beside the installation example. The controls below describe what each workflow covers. The workspace contains a local builder, verifier, samples, a static index and locks. The [release workflow](../docs/publishing.md) supports opt-in TestPyPI uploads and tagged production releases. Revocation services are prospective.

### Which decision is being made?

| Operation | What it establishes | What the operator must still trust |
|---|---|---|
| `build` with a reviewed recipe | The downloaded inputs match the pins chosen by the recipe. A checksum list must contain exactly one entry for the requested filename. | The Python recipe, pin selection, builder, decoder and execution environment. |
| `verify` with independent evidence | The command wheel matches a complete reconstruction byte for byte, or the SDK wheel has the same SHA-256 as its reconstruction. Both must have the reconstructed filename. | The verifier, external evidence, selected member or SDK commands, reviewed runtime digest, and the remaining release declarations. |
| Install by name or version | The installer resolves a candidate under its index policy. | The names, publisher, index, available candidates and any other resolver inputs. This path never invokes our verifier. |
| Install the verified local wheel with a protected digest | A fresh install can require the exact bytes approved by the reviewer, even if the storage location changes hands. | The reviewer, authenticated approval, installer and local machine. |
| Run a command | The launcher selects a packaged executable, or the command is itself the upstream executable. | All executable code, the project, host libraries, environment, runtime dependencies and writable state. |

Keep the digest of each input and output separate. The archive digest covers what the producer ships, the executable digest covers one file and the wheel digest covers what we distribute. Repacking changes the bytes. A wheel can carry the official executable and additional files. Its own [`RECORD`](https://packaging.python.org/en/latest/specifications/binary-distribution-format/) and `upstream.json` are useful inventories, both controlled by the wheel producer. Approval must enter through another channel.

**Runtime changes, 22 December 2026.** A genuine upstream archive can accompany a harmful launcher policy or plugin. Version 0.6 requires an independently approved [runtime digest](../docs/security.md#approve-the-launcher) during verification of every wrapped package. A plugin supplied by a wheel is read as bytes. The digest covers the distribution, environment and cleanup declarations and the plugin's SHA-256. The [plugin tests](../tests/test_plugins.py) include a complete rebuild with an altered plugin and a regenerated inventory. An approved policy can still contain unsafe behavior. Review hooks and their module-level code before execution, including cleanup. A reviewer who trusts a digest from the same untrusted wheel gains no protection against substitution.

### What if the official download and checksum both change?

| When trust was established | Result |
|---|---|
| We kept a protected digest before the incident | Modified bytes fail the old pin. A surviving approved copy remains usable subject to current security policy. The origin may still prevent new downloads. |
| The first observation comes from a compromised site | A matching digest confirms consistency only. An existing signing policy, an authenticated historical record or an independent rebuild can supply another reference. A second request to the same authority adds little. |
| The authorized build or signing workflow was already compromised | A valid signature can cover a harmful release. Check independently reviewed sources and rebuild where feasible. If the source itself contains the harmful behavior, successful reproduction can preserve it. Hold the release if the required confidence is unavailable. |

For **Go**, [`gorebuild`](https://go.dev/blog/rebuild) can compare releases with builds from source, accounting for code signatures on macOS. Run it independently with reviewed sources and tools for stronger assurance. Wheel Recipes currently starts with a prebuilt archive.

For **Lean**, the [4.37.1 release API](https://api.github.com/repos/leanprover/lean4/releases/tags/v4.37.1) reported `immutable: false` at review time. Its digest and asset share a release authority. Save reviewed pins outside that account, keep the original archive, and verify any available provenance against a preselected producer identity. [GitHub release immutability](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) would add protection against later edits. No independent Lean source rebuild or producer signature check was performed here.

For **GitHub CLI**, the recipe pins a checksum list. The [historical comparison](verification.md#github-cli-21080) checked GitHub attestations. Within our CLI, only explicit `verify --identity ... --release ...` checks the signature with Cosign. A build can hash a declared bundle. Require proof that the signature check ran whenever the policy calls for it.

## Threats and controls

The review draws on the [SLSA supply chain threat categories](https://slsa.dev/spec/v1.2/threats) and [TUF update threats](https://theupdateframework.io/docs/security/). Each rating applies to the specific event in its row. **Enforced** means the named code path checks it. **Conditional** needs a separate user or release step. **Partial** means material exposure remains. **Open** means there is no corresponding control today. **Future** covers proposed distribution services.

### Selecting and fetching a release

| Threat | Current protection | Remaining action |
|---|---|---|
| 01. Download substitution in transit, in a mirror, in a cache or in a local input directory | **Enforced** against a trusted pin. [Commands](../wheel_recipes/sources.py) and [SDKs](../wheel_recipes/sdk.py) check SHA-256 before decoding. The SDK hashes a private copy and reads that copy. | Keep pins independent of the download. Treat changes to known assets as review events. Do not refresh a pin to make a failed build pass. |
| 02. Replaced checksum list, ambiguous names or disagreement between list and direct pin | **Enforced** for pinned lists in [the builder](../wheel_recipes/sources.py). It checks the list digest, exact filename, uniqueness and agreement. | Authenticate any external list supplied to the verifier. A list obtained beside a new download can share its compromise. |
| 03. Wrong signer, unrelated repository, wrong tag or missing signature | **Conditional**. [Signature mode](../wheel_recipes/verify.py) checks a GitHub Actions identity, issuer, calling repository, tag and release URLs. It requires the signed list. The SDK path uses direct hashes only. | Set the allowed mode and signer externally. Where signatures are required, forbid fallback to a bare checksum. Trust the Cosign executable and roots separately. Review workflow changes behind mutable references. |
| 04. Official account, build system or maintainer compromised before approval | **Open** for a harmful but internally consistent release. | Use the timing and recovery rules above. Preserve prior evidence and quarantine unexplained changes. |
| 05. Unwanted network destinations or redirects | **Partial**. [URL validation](../wheel_recipes/__init__.py) restricts syntax and initial scheme. Fetchers check the final HTTPS URL. Project-specific host and redirect rules are absent. | For automated builds, constrain outbound access and validate every hop against approved release and CDN origins. Fetch to private storage, then build offline. A Python recipe can make its own requests. |

### Building and verifying

| Threat | Current protection | Remaining action |
|---|---|---|
| 06. Malicious Python recipe or unreviewed pin update | **Open** on the builder. [`runpy.run_path`](../wheel_recipes/loader.py) executes the recipe before any DSL validation, including with `--from-dir`. Verification avoids recipe execution. | Review recipe and pin changes as executable code. Isolate builds from credentials and release rights. For third-party submissions, accept a restricted data manifest or require review before execution. |
| 07. Compromised verifier, bootstrap tool, build backend, optional decoder or Cosign installation | **Partial**. [Decoder choices](../wheel_recipes/archives.py) are fixed in the engine. A wheel cannot request an arbitrary import or package install. [The lock](../uv.lock) covers resolved project dependencies. Direct `uv pip install .` does not enforce that lock. | Protect Python, uv, the engine and system tools separately. Review and pin exact files, including optional extras for each target. Keep the verifier environment independent of the builder. Use an installed verifier with [Python isolated mode](https://docs.python.org/3/using/cmdline.html#cmdoption-I) in a trusted working directory. |
| 08. Archive path traversal, duplicate entries, unsafe links, devices or unexpected file modes | **Enforced** for the [selected command members](../wheel_recipes/sources.py) and [SDK path and link rules](../wheel_recipes/sdk.py). No filesystem extraction of the tar. Commands select two distinct regular files. SDKs enforce a root, normalized uniqueness, link resolution to included files and normalized modes. | Test filesystem-specific collisions and unsupported file types on each target. Keep these checks for every new container reader. Review all SDK contents, including libraries and build tools. |
| 09. Resource exhaustion from compressed input or malformed archive metadata | **Partial**. Command limits include 100 MiB input and 256 MiB expanded tar. SDK limits include 1 GiB input, 6 GiB tree, 60,000 entries and 2 GiB output. [Evidence](../wheel_recipes/verify.py) is size-limited and stored uncompressed. ZIP directory parsing precedes entry-count checks. | Limit CPU, memory, temporary disk, total time and concurrent jobs outside the process. Bound metadata and decoder resources, and test controlled failure. [Python's archive guidance](https://docs.python.org/3/library/tarfile.html#extraction-filters) recommends additional checks. |
| 10. Unexpected files, altered executable, launcher, permissions, dependencies or metadata, even with a regenerated inventory | **Enforced** during [full reconstruction](../wheel_recipes/verify.py) for a fixed set of declarations. This covers the complete wheel including startup hooks such as [executable `.pth` lines](https://docs.python.org/3.14/library/site.html). | Require verification or an independently approved whole-wheel digest before installation. Checking only the embedded executable cannot detect all changes. |
| 11. Genuine archive paired with an unapproved package identity, target or packaging revision | **Partial**. The caller specifies an archive and member or SDK commands. [Command](../wheel_recipes/verify.py) and [SDK](../wheel_recipes/verify.py) reconstruction also use candidate-supplied fields. Matching a reconstruction proves consistency with these inputs. | Check all expected declarations against a separate release policy. Require the exact target, release and wheel digest. Check OS and ABI compatibility on the actual target. See the two-revision experiment below. |
| 12. Shared builder and verifier defect, or a compromised engine used for both roles | **Open** for a defect both runs share. The same [command renderer](../wheel_recipes/build.py) and [SDK renderer](../wheel_recipes/sdk.py) implement both operations. | Run a separately protected verifier. Cross-check extracted file inventories, bytes, executable bits and approved launchers with independent tooling. Record renderer and compression versions so benign differences can be investigated. |
| 13. Incomplete build set, stale output or artifact substitution between jobs | **Partial**. [SDK staging](../wheel_recipes/sdk.py) exposes a finished file without replacing an old one. [Command builds](../wheel_recipes/build.py) create files exclusively. A multi-target failure can leave earlier artifacts. | Build in a unique directory. Require the exact expected matrix and digests before promotion. Reject missing or extra files. Publish only verified immutable artifacts, never a directory glob. |

### Publishing, resolving and installing

| Threat | Current protection | Remaining action |
|---|---|---|
| 14. Compromised project account, publishing token or release domain | **Partial**. [Automatic releases](../docs/publishing.md) use distinct accounts and branch-restricted environment secrets per index. A leaked token permits uploads across that account's catalog. Any workflow on an allowed branch could request that environment. | Protect the main branch and workflow edits. Use phishing-resistant MFA, rotate compromised tokens and audit all affected releases. Optionally use [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/security-model/) with a restricted environment per project and revoke the broad tokens. |
| 15. Compromised action, untrusted PR, shared cache or CI artifact handoff | **Partial**. The workflow pins action revisions, disables shared build caches, uses artifact IDs and isolates upload permissions. A genuine publisher can still upload bad bytes. | Separate unprivileged builds, independent checks and a minimal upload job. Lock workflow dependencies or pin reviewed full commit SHAs. Separate caches and runners by trust level. Grant publishing identity only to the protected uploader. [GitHub guidance](https://docs.github.com/en/actions/reference/security/secure-use) covers these boundaries. |
| 16. Wrong publisher or missing attestation accepted as equivalent | **Open** for public distribution. The current CLI checks upstream evidence. It has no PyPI publisher policy. A [PyPI Publish attestation](https://docs.pypi.org/attestations/publish/v1/) identifies who published the distribution. | When publishing, issue and independently check [PyPI attestations](https://docs.pypi.org/attestations/security-model/) against the expected repository and workflow. Treat missing required evidence as failure. For external hosting, distribute signed release metadata and check the same identities. |
| 17. Lookalike names, name reuse or dependency confusion between indexes | **Conditional**. An approved local file with a digest avoids name resolution. The generated wheels declare no Python dependencies. The provisional names confer no ownership. | Prefer direct hashed files. If resolving by name, restrict indexes and bind each package to its intended source. Review [uv index priority](https://docs.astral.sh/uv/concepts/indexes/) and [PyPI's examples](https://docs.pypi.org/using-pypi/package-security/common-attacks/). |
| 18. Mirror or static index changes a wheel, digest link or metadata sidecar together | **Conditional**. The [static example](standards.md#intel-mac-experiment) carries hashes. The [Simple API](https://packaging.python.org/en/latest/specifications/simple-repository-api/) permits metadata and file hashes from the same index. A compromised index can replace its own assertions. | Authenticate the exact wheel lock outside the index. Check sidecars against wheel metadata before promotion. Install verified local files without consulting index metadata. |
| 19. Modified requirements, lock, expected signer or verification instructions | **Open** if the attacker controls the user's trust input. A lock stored next to a wheel can be replaced with it. | Protect approvals in a separately controlled review channel. Verify the signed statement or trusted repository revision before interpreting any requirements. Keep recovery keys and approvals separate from release CI. |
| 20. Rollback, frozen updates, mixed release sets or continued use after withdrawal | **Partial**. A fixed wheel digest stops silent movement away from that file. An old approved lock can remain valid indefinitely. | Maintain an authenticated current release set with serial, expiry, withdrawals and last accepted state. Separate intentional version pins from update discovery. For a live catalog, adopt an established [TUF implementation](https://theupdateframework.io/docs/overview/). |
| 21. Source distribution fallback, editable dependency or unexpected dependency resolution | **Conditional**. The [documented local installation](../docs/security.md#install-the-approved-file) restricts inputs to direct wheels and disables dependencies. | Keep that path for the native payload. Use fresh environments, review all requirement inputs and avoid arbitrary project installs. Follow [secure install guidance](https://pip.pypa.io/en/stable/topics/secure-installs/). |
| 22. File substitution after verification, stale cache or reused installation | **Conditional**. [`--requirements`](../wheel_recipes/__main__.py) writes the verified digest. A fresh [hash-checked uv install](https://docs.astral.sh/uv/reference/cli/) enforces it while the requirements remain trusted. | Use a private directory, a new target environment and no shared cache. Protect the file until installation. An install result in an existing environment is insufficient evidence about files already present. |

### Running, maintaining and recovering

| Threat | Current protection | Remaining action |
|---|---|---|
| 23. Executable shadowing, changed libraries or files modified after installation | **Partial**. [Runtime launchers](../wheel_recipes/_runtime.py) resolve the tool under their own prefix. They still depend on the interpreter, installed package and host environment. Other packages can supply the same command. | Use a private environment, one provider per command, explicit executable paths and a known `PATH`. Control loader settings and filesystem access. Recreate from approved artifacts if integrity is uncertain. |
| 24. A toolchain switch, fetched dependency, project build script or writable runtime cache changes what runs | **Partial**. Go sets [`GOTOOLCHAIN=local`](https://go.dev/doc/toolchain). Lean launches directly. Modules, [Lake configuration and caches](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Lake/) and project scripts have separate trust decisions. | Approve project dependencies and scripts separately. Restrict network and cache sharing per project. A downloader would also need verification and version policy at every fetch. |
| 25. Access to user data, credentials or other projects during build or execution | **Open**. A [venv](https://docs.python.org/3/library/venv.html) separates installed packages. The OS grants process privileges. State and external effects can survive deletion. | Keep tokens, signing keys and SSH agents out of untrusted jobs. Use a restricted OS account, sandbox or VM where needed. Limit egress. Treat deletion as cleanup only. |
| 26. Vulnerable but authentic tool or decoder remains deployed | **Open**. No continuous advisory review or revocation mechanism is present. | Inventory native versions, embedded libraries, generator and decoder versions alongside wheel hashes. Monitor upstream advisories and maintain a withdrawal procedure. Scanning Python package names alone misses native components. |
| 27. Origin outage, removed release or unavailable trust service | **Partial**. Local verified inputs and wheels can be used without an index. Cosign may need trust material. | Retain approved archives, signatures, trust metadata and lock history where permitted. Test restoration and expiry handling. If required evidence is missing, pause that release. |

## Incidents that inform this assessment

| Published incident | Lesson for Wheel Recipes |
|---|---|
| [PyTorch nightly, 2022](https://pytorch.org/blog/compromised-nightly-dependency/) | A package on PyPI shared a name with an intended private dependency. Local files and explicit origin selection address this class of confusion. |
| [XZ Utils, 2024](https://tukaani.org/xz-backdoor/) | Signed release tarballs contained a backdoor. Repackaging an authentic compromised release faithfully can preserve the problem. The incident involved specific software releases, independent of the choice of compression format here. |
| [Ultralytics, 2024](https://blog.pypi.org/posts/2024-12-11-ultralytics-attack-analysis/) | PyPI documented a build cache compromise affecting a legitimate workflow and a later use of an old upload token. Both the build environment and the publication route need controls. |
| [LiteLLM and Telnyx, 2026](https://blog.pypi.org/posts/2026-04-02-incident-report-litellm-telnyx-supply-chain-attack/) | PyPI traced malicious releases to exposed tokens following a dependency compromise. Tools used in CI also belong in the trust model. |

## What to change first

Priorities assume the current local workflow followed by possible public distribution. Numbers refer to the rows above. Control the runtime separately for every install (23–25).

| Priority and owner | Action | Acceptance check |
|---|---|---|
| **Now · maintainers (10, 11, 17–22)** | Document the origin, the checks performed during packaging and the [optional verification workflow](../docs/security.md). | The installation instructions say which checks run automatically and how to compare the wheel with the original release. |
| **Optional · teams with automated release policies (02–04, 11, 16)** | Consider a data-only release record if a team needs to enforce its own approval rules. | A team can reject an unexpected distribution, revision, target, origin or verification mode even with a genuine archive. |
| **Before public release · maintainers (06–07, 12–16)** | Separate build, independent verification and upload. Bind the release set to protected approval. Use distinct version numbers for changed distributions, lock the engine and dependencies by digest, and record build provenance. | The build job has no upload access. The upload job accepts exactly the approved filenames and digests. A clean consumer verifies the published set independently. |
| **Before accepting untrusted submissions · operators (05–09, 25)** | Isolate recipe execution and archive inspection. Restrict network, storage, time and memory. Keep the verifier and trust inputs outside the submission. | A task can be stopped without exposing secrets or altering a subsequent release. A failed target prevents promotion of the set. |
| **Before automatic updates · catalog owner (18–20, 26–27)** | Add freshness, withdrawal, recovery and rollback checks. Test loss of the primary mirror and of one publisher identity. | A stale catalog or withdrawn file cannot authorize a fresh update. An intentional historical install requires a separate explicit decision. |

### Proposed release record

This design is an option for teams that want centralized approval. It is outside the normal installation workflow. The current CLI would need a new verification option for this record.

- **Intent** — distribution, upstream project, upstream version, packaging revision, platform, expected commands and approved runtime settings, plugin digest or member paths, SDK root, license and provenance policy.
- **Inputs** — exact archive filename, URL and SHA-256, authenticated checksum or attestation references and required signer, issuer, repository and release identity when applicable.
- **Build** — reviewed recipe revision, engine artifact digest, interpreter, decoder and compression versions, builder identity and independent verifier result.
- **Output** — exact wheel filename, size, SHA-256 and expected publisher identity. Use a [PyPA lock](https://packaging.python.org/en/latest/specifications/pylock-toml/) for installer-facing file pins.
- **Lifecycle** — approval identity, catalog revision and expiry, withdrawal status and replacement version.

The reviewer controls this record independently of the wheel host. Consumers need a prior way to authenticate the reviewer. Protecting both with the same account leaves a single point of failure. One independent review per release and platform can serve many users, avoiding a second SDK download for every installation. Users can still reproduce the comparison themselves.

### Incident response

1. Stop promotion and new installs of the affected hashes. Preserve logs, signed evidence, release metadata and both known-good and suspect digests. Investigate mismatches before changing any pins.
2. Identify affected platforms, wheels, environments and CI jobs. Separate download-only exposure from installation, Python startup and execution. If code could have run with secrets, isolate those systems and revoke or rotate exposed credentials from a clean system.
3. Publish a withdrawal through a trusted channel, notify users and report malicious distributions to the hosting service. Rebuild and verify from a clean environment with reviewed inputs and a new package version or revision.
4. Recreate affected environments and caches from approved files. Review effects outside the venv. Re-establish trust in the release channel before resuming updates.

## Evidence from this review

Local defensive review on Intel macOS with CPython 3.14.11, zlib 1.2.12 and uv 0.14.0. The evidence covers the reviewed source and the files below. No release was published, no third-party service was tested for vulnerabilities and no newly downloaded native program was run. The review covers the design, source and normal checks. It makes no claim of formal certification.

- All **23 tests** passed with `python3.14 -B -W error -m unittest discover -s tests -v`. The [command tests](../tests/test_recipes.py) cover altered files with regenerated inventories, independent trust inputs, failure of a mocked signature check and verification without the recipe. The [SDK tests](../tests/test_sdk.py) cover unsafe paths, link chains, wrong hashes, extra entries, optional codecs and launchers. `uv --offline lock --check` passed. This checks lock consistency only.
- Compared four Go archive digests against the [Go catalog](https://go.dev/dl/?mode=json&include=all) and four Lean digests against the [Lean release data](https://api.github.com/repos/leanprover/lean4/releases/tags/v4.37.1). All eight matched. The [GitHub CLI](https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_checksums.txt) checksum list matched its pin. These are consistency checks against the current publishers.
- Built and installed a temporary verifier from the working tree. From outside the checkout, reconstructed the Intel Mac wheels for Go and Lean from separate upstream downloads using their archive digests.
- Confirmed that the two local SDK wheel hashes match the sample requirements, `pylock` and static HTML entries. Each metadata sidecar matched its wheel and its advertised hash. All samples reside in one workspace, so these copies provide no independent endorsement.
- **Verifier identity.** The stored local 0.3.0 engine wheel still matched its [historical digest](verification.md#engine-030), beginning `772d3fc1`. A temporary build at the start of this review also identified itself as 0.3.0, with digest beginning `08364a89`. The source has changed since that earlier build, including the shared reader module. This is ordinary local development. Use a distinct version and a reviewed digest when distributing changed code.
- **Installation check.** With one incorrect digit in the expected Go wheel hash, uv rejected the install in an empty environment. Neither the command nor its SDK tree was present. A separate fresh environment accepted the verified local requirements with networking, indexes, cache, interpreter downloads and dependency resolution disabled.

| Intel Mac wheel | SHA-256 after reconstruction | Installed SDK files | Installed scripts or commands |
|---|---|---:|---:|
| Go 1.27.5 | `e0491ea96eb25881f4133c8bb3c600f51b776c3b88e54a48bb10fd891cd6aa21` | 15,674 | 2 |
| Lean 4.37.1 | `8b76963c4437b2c5d7654f4b9c1d7e7661dfacf89859af6efc048581aabfcd5b` | 18,687 | 5 |

A separate comparison read each wheel's `.data/data` and `.data/scripts` entries and the corresponding installed files. All **34,369** matched in SHA-256 and executable status. No extra regular files were found in the two installed SDK trees. This count excludes installer-managed metadata and the environment's own files. The check covers a fresh Intel Mac installation at one point in time. Linux, Windows, Apple Silicon, third-party hosting and automatic updates were outside this installation test.
