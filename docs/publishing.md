# Publish changed recipes

In this repository, merge a reviewed pull request into `main` to release the affected distributions. [GitHub Actions](../.github/workflows/publish.yml) builds each eligible recipe and [promotes the same wheels](../.github/workflows/catalog.yml) through TestPyPI and PyPI. The first successful file upload creates the project on that index, subject to its name, quota and account policies. There is no per-recipe publisher setup in this mode.

## Release a recipe

1. Edit `recipes/<directory>/recipe.py`, its optional `plugin.py` or its `README.md`. These three files determine which distributions a push selects. A new recipe needs a unique distribution name. Check [naming rules](https://docs.pypi.org/project-management/choosing-a-name/), redistribution rights, platform support, license files and upstream pins before merging.
2. Update the version and hashes for a new upstream release. To change the bytes of an existing version, increment `revision`. For example, `revision=1` makes `1.2.3.post1`. The README is part of the wheel. Refresh the [runtime digest](security.md#approve-the-launcher) after launcher, runtime policy or plugin changes. A shared generator change needs explicit revision bumps for the affected recipes.
3. Review the pull request and merge it. Follow the [workflow run](https://github.com/Kerrigan29a/wheel-recipes/actions/workflows/publish.yml). Check the package page on each index after its first successful upload. A GitHub artifact alone does not register a project.

| Event with `PUBLISH_ON_MERGE=true` | Result |
|---|---|
| Open or update a pull request | Run tests and static checks without publishing credentials. |
| Merge into `main` | Check the push, build changed distributions and promote each verified set automatically. |
| Direct push to `main`, force push or branch creation | Build and inspect eligible changes without uploading to either index. |
| Run workflow manually on `main` | Rehearse the full eligible catalog through inspection. Neither upload job runs. |
| Push a tag, edit only shared documentation or tests, or remove a recipe | No package upload. Existing releases stay in place. |

The planner compares both endpoints of the push. Renames select the new path. GitHub must report a [merged pull request associated with the push tip](https://docs.github.com/en/rest/commits/commits#list-pull-requests-associated-with-a-commit) for this repository and base branch `main`, with exactly that merge SHA. An unmatched push stays a preview. A failed API call stops the run. The generator and local `dist/` directory are outside the release process.

## One-time setup for automatic publication

Use separate [TestPyPI](https://test.pypi.org/manage/account/token/) and [PyPI](https://pypi.org/manage/account/token/) accounts dedicated to the catalog. Verify each email address, enable two-factor authentication and create one [API token](https://docs.pypi.org/publishing/publishing-to-pypi/#using-an-api-token) with scope **Entire account** per index. A project-scoped token cannot create a new project. Each token can publish to every current and future project that its account can manage. Keep unrelated projects out of these accounts.

Create the following [GitHub environments](https://github.com/Kerrigan29a/wheel-recipes/settings/environments). Allow only the **branch** `main`, with no tag patterns or required reviewers for unattended releases. Store the complete token, including its prefix, as an **environment secret** in the matching environment. Keep tokens out of repository secrets, variables, build jobs and source files.

| Environment | Environment secret | Upload endpoint |
|---|---|---|
| `catalog-testpypi` | `TESTPYPI_API_TOKEN` | `https://test.pypi.org/legacy/` |
| `catalog-pypi` | `PYPI_API_TOKEN` | `https://upload.pypi.org/legacy/` |

Set the repository [Actions variable](https://github.com/Kerrigan29a/wheel-recipes/settings/variables/actions) `PUBLISH_ON_MERGE` to `true`. Setting it to `false` pauses publication while keeping previews. Removing it selects the separate Trusted Publishing mode below. Changes to this setting do not retroactively release existing recipes.

Protect `main` and review workflow changes particularly carefully. A branch restriction allows another workflow on that branch to reference the same environment. Anyone able to change trusted workflows can potentially use the tokens. Review recipes as executable code. Revoke a suspected token at the affected index, replace the matching GitHub secret and review all releases made with that account.

## Verification and recovery

- [Build](../scripts/release.py) checks upstream pins and reconstructs each eligible wheel. Preparation runs without either index credential. All selected builds must finish successfully and provide artifacts from the current attempt before the catalog proceeds.
- [Inspect](../scripts/catalog.py) reads each artifact by ID on a fresh runner. It checks filenames, project and version metadata, upload sizes and SHA-256 digests, then compares both [index release records](https://docs.pypi.org/api/json/). Each distribution proceeds independently after preparation.
- The TestPyPI job downloads the selected artifact and uses the pinned [PyPA publisher](https://github.com/pypa/gh-action-pypi-publish) with its environment secret. Upload jobs have no checkout, no repository permissions and no OIDC permission. They never run recipe code.
- A separate job waits for TestPyPI to report the complete, exact set of filenames and digests before the PyPI job can run. The last job checks the same set on PyPI. These checks use public index metadata. A consumer can also [verify a wheel against the upstream archive](security.md).
- For a transient failure or partial upload, **re-run all jobs on the original merge run**. Each index receives only missing files. Matching releases skip the upload and still undergo the final check. An unexpected file, a yanked file or a different digest stops that distribution. Investigate the discrepancy before making a new revision. A failed readback cannot undo a public upload.

Token uploads do not produce the [PyPI attestations](https://docs.pypi.org/attestations/producing-attestations/) available with Trusted Publishing. Choose the alternative below when per-project publisher identity is the priority.

## Optional per-project Trusted Publishing

This mode uses OIDC and release tags. To switch, pause automatic publication with `PUBLISH_ON_MERGE=false`, remove the two account secrets and revoke their tokens. Set up [pending publishers](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) for new names or [publishers for existing projects](https://docs.pypi.org/trusted-publishers/adding-a-publisher/) on each index. Enter owner `Kerrigan29a`, repository `wheel-recipes`, workflow `publish.yml` and the matching environment in the [recipe catalog](../recipes/README.md#optional-trusted-publishing-environments). Restrict the test environment to branch `main` and production to the recipe's tag pattern. Protect release tags.

Set the repository variable `TESTPYPI_PROJECTS` to a comma-separated list of configured distribution names. Remove `PUBLISH_ON_MERGE` to enable this mode. Pushes to `main` stage listed projects on TestPyPI. Unlisted projects receive build previews. Tag the exact commit on `main` that changed the recipe relative to its first parent, using the directory name and full wheel version. For example, for `recipes/demo/` version `1.2.3.post1` run the following commands.

```bash
git tag -a demo-v1.2.3.post1 -m "Release local-demo 1.2.3.post1"
git push origin refs/tags/demo-v1.2.3.post1
```

Production requires matching TestPyPI filenames and hashes. Only the OIDC upload job can request an identity token. It publishes with attestations.

## Local targets

Generic Linux SDK tags such as `linux_x86_64` and `linux_aarch64` fall outside [Warehouse's supported platform tags](https://github.com/pypi/warehouse/blob/main/warehouse/utils/wheel.py). Retain them for local builds until compatible Linux baselines are established. Set `local_only=True` when redistribution or the [default file size limit](https://docs.pypi.org/project-management/storage-limits/) prevents upload. The planner reports skipped targets. A release tag without any eligible target fails.
