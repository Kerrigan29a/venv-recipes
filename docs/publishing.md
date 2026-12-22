# Release a recipe

This repository publishes changed recipes when a pull request merges into `main`. GitHub Actions builds each eligible distribution and checks the files on TestPyPI before publishing the same wheels to PyPI. The first successful file upload creates the project on that index, subject to its name, quota and account policies.

To set up another repository or use per-project Trusted Publishing, follow [Run your own catalog](own-catalog.md).

## Prepare the pull request

1. Edit the manager in `recipes/<directory>/`. The package README, launcher code and optional plugin are part of the wheel. A new upstream release following the same policy needs no package update.
2. Run the [release checklist](recipes.md#release-checklist). For changed manager bytes, set a new version or increment `revision`. For example, `revision=1` makes `1.2.3.post1`. Set `local_only=True` to keep a manager out of both indexes. For a public release, run `python -m scripts.review` in the trusted checkout. It prints a unified diff and exits with status 1 when changes are needed. It updates examples in memory before computing the proposed wheel digest. Review the diff, reproduce the wheel independently, then record the approved values. The command never writes files or contacts an index.
3. Before merge and on the resulting push, the [planner](../scripts/release.py) rebuilds the eligible catalog offline. It reads the approved pins at the base commit as data. It skips identical releases, including comment-only edits and directory renames. A changed wheel with the same version or a missing approval stops publication. The error lists affected managers. A shared runtime change can require several deliberate version updates.
4. Review the pull request and merge it. Follow **Actions → Check and publish changed recipes**. Deleting a recipe leaves published versions in place. Keep the [reviewed source revision](development.md#reproduce-earlier-manager-builds) with each release.

The catalog tests check the install and verification examples, catalog links and wheel pins together. Every public recipe needs an adjacent `requirements.txt` with hashes for its dependencies, including the decoder versions and Python markers declared by its wheel. Review those hashes independently. The checks also compare the generated commands across packages, including manager and cleanup names. On a conflict, choose distinct command names before release. Packages outside this catalog may still install conflicting commands.

**Check for pending promotions before merging a shared runtime update.** Promotion rebuilds the exact version on `main`. Once another version replaces it, the old TestPyPI release is still available but the normal promotion command can only promote the current version.

## What triggers a release

| Event with `PUBLISH_ON_MERGE=true` | Result |
|---|---|
| Open or update a pull request | Run tests and static checks without publishing credentials. |
| Merge into `main` | Build and publish eligible changes automatically. Use `[testpypi-only]` in the merge commit message to stop after TestPyPI verification. |
| Direct push to `main`, force push or branch creation | Build and inspect eligible changes without uploading to either index. |
| Run the workflow manually on `main` with **promote** empty | Rehearse the full eligible catalog through inspection. |
| Run the workflow on `main` with **promote** set to `project==version` | Check and promote exactly that release from TestPyPI to PyPI. |
| Push a tag, edit only shared documentation or tests, or remove a recipe | No package upload. |

GitHub must report a [merged pull request associated with the push tip](https://docs.github.com/en/rest/commits/commits#list-pull-requests-associated-with-a-commit) for this repository and base branch `main`, with exactly that merge SHA. An unmatched push stays a preview. A failed API call stops the run. The generator and local `dist/` directory stay out of uploads.

## Stop at TestPyPI

Include `[testpypi-only]` in the **final commit message on main**. For a squash merge, check the message in the merge dialog. A marker confined to a PR comment or an earlier commit has no effect. It applies to every recipe in that merge. Staging contacts only TestPyPI for index checks. Production name or digest conflicts will surface at promotion. Re-running the same push keeps the restriction. Check that `verify-testpypi` succeeded and both production jobs were skipped.

To publish one staged release later, use **Actions → Check and publish changed recipes → Run workflow** on `main` and enter the exact distribution and version in **promote**. With [GitHub CLI](https://cli.github.com/manual/gh_workflow_run), substitute your repository and release in this command.

```sh
gh workflow run publish.yml --repo OWNER/REPOSITORY --ref main -f 'promote=venv-demo==0.1.0'
```

Follow the new run through `verify-pypi`. The command starts a workflow and needs no local PyPI credential. It works only in the active catalog token model. Keep the matching version, recipe, wheel inputs and hashes on `main` until promotion. The workflow reconstructs the manager and compares its filename and SHA-256 with TestPyPI without downloading an SDK. A missing, extra, yanked or changed wheel stops promotion. If PyPI already contains the approved wheel, the upload is skipped. Manual promotion never writes to TestPyPI.

## What the workflow checks

The plan carries one recipe, distribution name and version per candidate. Each candidate has exactly one `py3-none-any` wheel. Upstream executables and dependency wheels stay out of the upload.

1. [Preparation](../.github/workflows/publish.yml) builds and independently reconstructs the manager without publication credentials. For a new release or explicit rehearsal it resolves the current stable release once, checks the archive SHA-256 for each managed target and measures the installation without running native code. All selected builds must finish successfully and provide artifacts from the same run attempt.
2. [Inspection](../scripts/catalog.py) reads each artifact by ID on a fresh runner. It checks the filename, metadata, size, pure Python tag and SHA-256 against the owning recipe's approved pin. It checks the [index release records](https://docs.pypi.org/api/json/) for the requested destination. A rehearsal checks both indexes without uploading.
3. Each [upload job](../.github/workflows/catalog.yml) downloads the same immutable artifact by ID and uses the pinned [PyPA publisher](https://github.com/pypa/gh-action-pypi-publish) with a dedicated environment secret. These jobs have no checkout, repository permissions or OIDC permission. They never run recipe code.
4. A separate job checks the exact wheel and digest on TestPyPI. Production requires that check and explicit authorization from the release mode. After a PyPI upload another job checks its public release record. See [verification](security.md) for the corresponding consumer checks.

## Recover a partial release

If only `verify-testpypi` or `verify-pypi` failed, first inspect the corresponding index. Compare the filename and SHA-256 to the approved requirement. Confirmation retries absent records and transient failures with bounded waits. A conflicting file or hash stops immediately. Once the expected file is visible, **re-run the failed verification job**. This repeats the read and can unblock downstream jobs, including production publication for an authorized release. Verify the original destination first. A TestPyPI-only run remains TestPyPI-only.

If a build failed, an artifact is missing or the actual upload needs to be retried, **re-run all jobs on the original release run** after resolving the cause. Each manager is checked separately. An exact match on TestPyPI avoids repeat downloads of upstream archives. Only a missing release is uploaded. An unexpected file, a yanked file or a different digest stops that distribution. Investigate discrepancies before making a new revision. A failed readback cannot undo a public upload.

If a token is missing, check the [environment secret names](own-catalog.md#account-tokens) and the [named secrets passed to the reusable workflow](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows#passing-inputs-and-secrets-to-a-reusable-workflow). The caller must pass each name even when the value exists only in the upload environment. Keep the two tokens in their respective environments.

An old run uses its original workflow. If a fix requires a new workflow revision, merge the fix with an explicit new manager version or revision for each affected recipe. A comment alone cannot request another upload.
