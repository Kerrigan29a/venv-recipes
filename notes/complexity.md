# Essential and accidental complexity in Venv Recipes

22 December 2026 · [Reviewed revision 71525c1](https://github.com/Kerrigan29a/venv-recipes/tree/71525c149a7469259f235c3ebb3d0a2a2ada0fd5)

**Outcome of the review.** The catalog now generates only universal version managers. One release has one approved wheel. The [release planner](../scripts/release.py) compares wheel hashes with the base commit, and [the matching Git revision](../docs/development.md#reproduce-earlier-manager-builds) preserves older runtimes. Archive measurement and installation share one reader. Listing versions no longer downloads checksums. Staging works without contacting PyPI. A complete four-file check now hashes four files. The observations below refer to the revision linked above.

**Start with release reproducibility.** Each recipe should be able to choose when to adopt a runtime change. Today a comment in one shared file changes all four wheels, while the release planner selects none of them. A comment in one recipe can select a release and trigger 14 archive checks while leaving the wheel identical.

The practical test for accidental complexity is whether we can remove a dependency, decision or operation and keep every user-visible guarantee. Removing a guarantee changes the scope of the product. Moving the same decision to another class does little to simplify it.

## What must remain true

In [No Silver Bullet](https://www.cs.unc.edu/techreports/86-020.pdf), Frederick Brooks distinguishes the difficulty of specifying a system from the work imposed by its representation. I used a counterfactual for this review. If we replaced the implementation tomorrow, which decisions would users still need us to get right?

| Source of difficulty | Essential for this product | What would demonstrate a regression |
|---|---|---|
| Complexity | Distinguish the Python manager version, the selected native release and the exact installed bytes. Keep selection private to each venv. | A failed upgrade changes the active version, a project silently selects another one, or a cached release needs network access to run. |
| Conformity | Accommodate the producer's release conventions, archives, licenses, OS and CPU requirements, storage and cleanup behavior. | A valid upstream tag loses its spelling, the wrong binary runs, or routine cleanup destroys pending writes. |
| Changeability | Discover new stable releases without republishing the manager. Allow explicit switching, offline reuse and rollback. | A conforming upstream release needs a Python release, or an existing environment follows a moving default. |
| Invisibility | Make origin, selected version, state paths, verification evidence and publication destination inspectable. | A user cannot tell what will run, what will be deleted or which bytes reached an index. |

The central state transition is small. A fresh environment selects stable on first use unless the user chooses a release first. A working environment keeps its selection until a replacement has passed verification. [Download recovery](../docs/storage.md#download-recovery), a single installer at a time, private staging and an atomic change of the active version protect that rule during interruptions and concurrent runs. The exact retry delays, file layout and locking APIs are implementation choices.

Several checks look similar because they answer different questions. A reviewed wheel hash identifies the complete Python package. An archive hash identifies the download. A protected lock binds the release, platform, URL and expected installation receipt. A local receipt helps detect subsequent changes. An [external inventory](file-integrity.md) can also cover the manager and the rest of the environment. Keep those trust decisions separate. A producer able to replace both the archive and its published digest can still satisfy the default download check. See [manager security](threat-model.md).

## Where a small change spreads

All four [catalog entries](../recipes/README.md) publish one universal manager wheel each. Together they declare 39 managed targets, 43 additional archive selectors and 20 reference locks. These counts describe recipe entries. Several tools support the same host. There are no fixed binary distributions in this catalog.

I reproduced all four wheels from source and checked them against their committed pins and the copies downloaded from TestPyPI. I then changed one input at a time in memory and compared the wheel and manifest hashes. For the last column I supplied the changed path to the real [release planner](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/scripts/release.py) as a simulated push to main.

| Isolated change | Wheel hashes changed | Manifest hashes changed | Recipes selected |
|---|---:|---:|---:|
| Comment in shared `_transfer.py` | 4 | 0 | 0 |
| Comment in current `_releases.py` | 3 | 0 | 0 |
| Comment in the archived schema 2 release reader | 1 | 0 | 0 |
| One sentence in a recipe README | 1 | 0 | 1 |
| Comment in the same `recipe.py` | 0 | 0 | 1 |
| Increment that recipe's packaging revision | 1 | 1 | 1 |

The [catalog tests](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/tests/test_catalog.py) catch changed wheels whose hashes were left untouched. The manifest describes policy, while the wheel also contains the launcher source and package description. The different hash results are expected. The accidental work comes from having to infer the affected releases from paths alone.

### 1. Make runtime compatibility a deliberate choice

[`Manager.schema`](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/_manager.py) infers a runtime generation from features such as the provider, archive selectors and target tags. A new plain GitHub SDK can therefore inherit the older runtime. [The renderer](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/manager.py) substitutes three archived modules for schema 2. Those 796 lines match the preceding revision exactly. Its other eight runtime modules still come from the working source.

I generated a synthetic GitHub SDK wheel and passed locks between the current generator and the packaged reader. The generator accepted `1.09` and `2.1rc1`. The schema 2 reader rejected both. Both readers accepted `1.2` and `2.1-rc1`. The same synthetic recipe rendered with schema 3 accepted all four spellings. This demonstrates disagreement between policies. It does not imply a failed installation of an existing catalog release.

**Remove feature-based selection for new builds.** Give new managers the current runtime by default. Keep the compatibility choice in the builder and make older releases explicit. During reconstruction, dispatch only on a supported format from the independently hash-checked manifest. Derive and validate locks with rules compatible with that release. A verifier must never import code from the wheel it is inspecting.

Forcing the existing format choice explicitly in an isolated render reproduced all four original wheel hashes. Forcing schema 3 everywhere changed one. Preserve the old sources while the matching releases need offline reconstruction. A schema number alone cannot freeze the eight shared modules. Keep a reviewed source revision for each release and preserve the matching source bytes before changing a shared module. Never silently rebuild a staged release from newer templates.

### 2. Separate release selection from archive validation

The [loader](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/loader.py) reads the complete recipe README into the package description. The [planner](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/scripts/release.py) watches the recipe, README and plugin. With unchanged manager bytes and simulated downloads, preparing the 14-target recipe invoked `measure` 14 times. Explicit promotion of the same candidate invoked it zero times.

Use the existing offline rebuild to report affected distributions and compare them with the approved pins at the base revision. Require an explicit release version or revision and reviewed hash for every intended byte change. Fail with the list of affected projects when the choice is missing. Never turn a shared source edit into automatic publication of every affected project.

Skip live checks for an unchanged, already confirmed release. Keep an explicit retry path for incomplete uploads, the checks for new releases and the read-only rehearsal. Preserve the check that promotion uses exactly the staged bytes. Keep mutable instructions outside the packaged description if frequent editorial changes justify the split. A deliberate change to published metadata still needs a new revision.

### 3. Remove requests that cannot affect the requested operation

| Operation | Failure reproduced with local test doubles | Simpler behavior and acceptance test |
|---|---|---|
| List upstream versions | [Listing](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/_selection.py) calls [stable resolution](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/_releases.py) to mark the latest version. With a configured checksum list, an unavailable checksum host stopped the listing before the first page. | Make the latest designation a metadata query. Display availability without implying verification. With the checksum host down, listing works and a fresh install that requires the list still fails. Keep `list --installed` entirely offline. |
| Stage only on TestPyPI | [Artifact inspection](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/scripts/catalog.py) reads both indexes. A simulated PyPI timeout stopped inspection after a successful TestPyPI lookup. The production upload was already disabled. | Pass the intended destination to inspection. Staging should require only TestPyPI. Check production conflicts during promotion or during an explicitly requested two-index rehearsal. This defers discovery of production name conflicts. |

Keep the [upload jobs](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/.github/workflows/catalog.yml) isolated from recipe execution and keep separate credentials. The [caller](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/.github/workflows/publish.yml) distributes the decision across event types, a repository variable, a commit marker and two job inputs. For the active token workflow, resolve the intent once and test the following table. Reject unknown combinations and retain the authorization checks in each job that holds a credential.

| Intended operation | TestPyPI | PyPI |
|---|---|---|
| Read-only rehearsal | Inspect | Inspect |
| Stage only | Inspect, upload missing bytes and confirm | No requests |
| Stage and promote | Inspect, upload missing bytes and confirm | Inspect, upload missing bytes and confirm after TestPyPI succeeds |
| Promote one exact release | Require a complete matching release, never upload | Inspect, upload missing bytes and confirm after TestPyPI succeeds |

### 4. Share the rules that really are the same

- **Archive members.** The [bundled reader](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/sources.py) and [manager reader](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/_binary.py) both select an executable and a license. In an ordinary synthetic Unix ZIP without an executable mode the local wheel builder succeeded and the manager refused the command. With the mode present both succeeded. Decide the intended behavior once. Reuse the validated entry reader for member identity, type and license selection. Keep the different memory limits and preserve deliberate exceptions for historical formats. Test both outputs with the same fixture.
- **Host selection.** [Wheel eligibility](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/platforms.py) and [native host selection](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/_download.py) answer different questions. Both `manylinux_2_17_x86_64` and `manylinux_2_28_x86_64` map to `linux-x86_64`. A simulated glibc 2.17 host selected the latter when it was the only candidate. [PEP 600](https://peps.python.org/pep-0600/) describes a wheel compatibility promise. A managed binary can have different requirements. Express real runtime constraints independently of the wheel tag, preserve existing lock identifiers, and test the minimum supported host. Avoid imposing a libc dependency on a standalone binary that does not need one.
- **Full checks.** [The installed verifier](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/_download.py) hashes each command and then hashes every file, including those commands. In the [four-file fixture](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/tests/test_manager.py) with two commands, a full check performed six file hashes. A disposable prototype reused command digests from the same scan, keeping execute permission and receipt checks. It performed four file hashes. A normal warm launch still hashed one command. The prototype added four source lines, passed 49 focused tests and changed three wheel hashes. Defer it until a planned runtime release. Never reuse a previous invocation's digest as proof of current contents.

## Scope considered at the time of the review

At the reviewed revision the original builder could still produce and verify native wheels. Today's managers also use that machinery for optional local builds through [`local_sdk`](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/venv_recipes/manager.py). Dropping native wheel support would remove a documented capability. The smaller decision is whether this catalog still needs to **publish** bundled wheels. I would keep local builds, verification and all archive selectors, and stop extending the bundled publication path unless a real catalog entry needs it.

With one wheel per manager, a strict nonempty subset of a release is impossible. The partial-set handling in [catalog inspection](https://github.com/Kerrigan29a/venv-recipes/blob/71525c149a7469259f235c3ebb3d0a2a2ada0fd5/scripts/catalog.py) serves multi-wheel distributions. If the hosted catalog becomes manager-only, remove the subset artifacts and per-platform upload logic from that path. Keep retries for a missing wheel, an interrupted readback, or a run where some projects succeeded and others failed. Preserve the separate [Trusted Publishing option for forks](../docs/own-catalog.md) while it remains supported.

Do not introduce a central service, a shared installed runtime dependency or another recipe language to save a few copies of Python source. Independent installations, reviewable per-tool policies and one disposable environment are useful properties. The current Python DSL already puts producer-specific rules and plugins next to the recipe.

## Suggested order

1. **Protect the existing releases.** Add generator-to-wheel lock compatibility cases and a report of changed wheel bytes versus intended releases. Keep all four current hashes reproducible. No index writes are needed.
2. **Remove unrelated dependencies.** Test staging with production unavailable and listing with the checksum host unavailable. Maintain all evidence checks where bytes are trusted. Change the installed runtime only in a deliberately versioned release.
3. **Consolidate archive rules and document host constraints.** Require cross-path fixtures and native tests on Linux, macOS and Windows. Keep the command-only launch fast.
4. **Decide publication scope separately.** Remove multi-wheel publication branches only if the catalog explicitly gives up that feature. Revisit smaller performance changes during the next runtime update.

### Measurement scope

The experiments ran offline on macOS Intel with Python 3.14.11 against the revision above. The planner received simulated changed paths. The render experiments changed source reads or the format choice in memory. The lock fixtures exercised the reader in locally generated synthetic wheels. The scan prototype ran in a temporary copy with `test_manager.py`, `test_binary.py` and `test_transfer.py`. File counts describe work performed, not elapsed time. No production code, recipes, release pins or workflow settings were changed.
