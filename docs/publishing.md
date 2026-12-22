# Release a recipe

This repository publishes changed recipes when a pull request merges into `main`. GitHub Actions builds each eligible distribution and checks the files on TestPyPI before publishing the same wheels to PyPI. The first successful file upload creates the project on that index, subject to its name, quota and account policies.

To set up another repository or use per-project Trusted Publishing, follow [Run your own catalog](own-catalog.md).

## Prepare the pull request

1. Edit `recipe.py`, `plugin.py` or `README.md` under `recipes/<directory>/`. The [planner](../scripts/release.py) compares both endpoints of the push. Renames select the new path. Deleting a recipe leaves published versions in place.
2. Check the [release checklist](recipes.md#release-checklist). For a new bundled upstream release, update the version and hashes. Refresh the [runtime digest](security.md#approve-the-launcher) after changing the distribution name, release URL, runtime settings or plugin. For [managers](recipes.md#sdk-managers), review the source, templates, manifest and adjacent `requirements.txt`. A manager release changes the Python distribution. New SDK versions are discovered at runtime.
3. For changes to the bytes of an existing release, increment `revision`. For example, `revision=1` makes `1.2.3.post1`. The package README is part of the wheel. If a change to the shared generator affects wheels, bump the affected recipes explicitly.
4. Review the pull request and merge it. Follow **Actions → Check and publish changed recipes**. Check the package page on each index after its first successful upload.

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

Include `[testpypi-only]` in the **final commit message on main**. For a squash merge, check the message in the merge dialog. A marker confined to a PR comment or an earlier commit has no effect. It applies to every recipe in that merge. Re-running the same push keeps the restriction. Check that `verify-testpypi` succeeded and both production jobs were skipped.

To publish one staged release later, use **Actions → Check and publish changed recipes → Run workflow** on `main` and enter the exact distribution and version in **promote**. With [GitHub CLI](https://cli.github.com/manual/gh_workflow_run), substitute your repository and release in this command.

```sh
gh workflow run publish.yml --repo OWNER/REPOSITORY --ref main -f 'promote=venv-demo==0.1.0'
```

Follow the new run through `verify-pypi`. The command starts a workflow and needs no local PyPI credential. It works only in the active catalog token model. Keep the matching version, recipe, wheel inputs and hashes on `main` until promotion. The workflow reconstructs the wheels and compares every filename and SHA-256 with TestPyPI. For a manager this step needs no SDK downloads. A missing, extra, yanked or changed wheel stops promotion. Only missing files can be uploaded to PyPI. Manual promotion never writes to TestPyPI.

## What the workflow checks

For an SDK manager the plan lists only `any`. Preparation resolves the current stable release once and uses the runtime's HTTPS and redirect policy to read each target archive. It checks the published SHA-256 before decoding, measures the SDK in a stream, logs the receipt digest and discards the temporary archive. No upstream executable runs. Inspection requires the pure Python wheel to match a reviewed hash committed under `recipes/`. The dependency wheels and SDKs stay out of the upload.

1. [Preparation](../.github/workflows/publish.yml) checks upstream pins and reconstructs every eligible wheel without either index credential. All selected builds must finish successfully and provide artifacts from the current attempt.
2. [Inspection](../scripts/catalog.py) reads each artifact by ID on a fresh runner. It checks filenames, project and version metadata, upload sizes and SHA-256 digests, then compares both [index release records](https://docs.pypi.org/api/json/). Each distribution proceeds independently after preparation.
3. The [upload jobs](../.github/workflows/catalog.yml) each download one artifact and use the pinned [PyPA publisher](https://github.com/pypa/gh-action-pypi-publish) with the corresponding environment secret. They have no checkout, repository permissions or OIDC permission. They never run recipe code.
4. A separate job waits for TestPyPI to report the complete set of filenames and digests before PyPI can receive the wheels. The last job checks the same set on PyPI. A consumer can also [verify a wheel against the upstream archive](security.md).

## Recover a partial release

For a transient failure or partial upload, **re-run all jobs on the original release run**. Each index receives only missing files. Matching releases skip the upload. An unexpected file, a yanked file or a different digest stops that distribution. Investigate discrepancies before making a new revision. A failed readback cannot undo a public upload.

If a token is missing, check the [environment secret names](own-catalog.md#account-tokens) and the [named secrets passed to the reusable workflow](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows#passing-inputs-and-secrets-to-a-reusable-workflow). The caller must pass each name even when the value exists only in the upload environment. Keep the two tokens in their respective environments.

If the fix changes the workflow itself, a rerun of an old commit still uses its original workflow. Merge the fix with a change to each affected recipe. A clarification in the `recipe.py` docstring can select a release without changing the wheel. Compare the rebuilt digests with the original build before retrying a partial release.

## Local targets

The [platform policy](../venv_recipes/platforms.py) applies the same allowlist during planning and inspection. [Warehouse](https://github.com/pypi/warehouse/blob/main/warehouse/utils/wheel.py) accepts `linux_armv6l` and `linux_armv7l` alongside supported manylinux and musllinux tags. Generic tags such as `linux_x86_64` stay local. Establish a compatible baseline before claiming [manylinux support](https://peps.python.org/pep-0600/). [Archive selectors and host-specific builds](recipes.md#upstream-archives) stay outside the release plan.

Set `local_only=True` when redistribution or the [default file size limit](https://docs.pypi.org/project-management/storage-limits/) prevents upload. The planner reports skipped wheel targets. A release tag without any eligible target fails.
