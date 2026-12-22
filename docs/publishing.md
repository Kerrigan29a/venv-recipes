# Publish a changed recipe

[GitHub Actions](../.github/workflows/publish.yml) checks the source on pull requests, pushes to `main` and recipe release tags. Only recipe wheels are eligible. The generator, examples and local `dist/` directory stay out of uploads.

| Event | Result |
|---|---|
| Pull request | Run tests and static checks without publishing permissions. |
| Push to `main` | Compare the previous and current trees for the entire push. Build projects whose `recipe.py`, `plugin.py` or `README.md` changed in their recipe directory. Upload enabled projects to TestPyPI. |
| New tag such as `demo-v1.2.3.post1` | Verify the corresponding recipe at a commit on `main`. Publish it to PyPI only if every filename and SHA-256 matches TestPyPI. |
| Documentation, generator or test changes alone | Run checks. No distributions are selected. |

On the first push all recipes count as additions. Renames select the new path. Deletions leave published releases intact. Recipe directory names use lower-case letters, digits, hyphens and underscores, beginning with a letter. Each recipe owns one distribution name. A changed recipe is trusted Python code. Review code, licenses, release pins, minimum platform versions and naming rights before enabling a package.

## Configure each project once

Use [Trusted Publishing](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) on each index. Sign in to [TestPyPI](https://test.pypi.org/manage/account/publishing/) and [PyPI](https://pypi.org/manage/account/publishing/) separately. For a new name add a pending GitHub publisher. For an existing project you control use its [publishing settings](https://docs.pypi.org/trusted-publishers/adding-a-publisher/). Pending publishers do not reserve names.

Enter owner `Kerrigan29a`, repository `wheel-recipes`, workflow filename `publish.yml` and the exact environment for that index. The environment is part of the trust binding. Each upload job has a separate identity. No password or permanent PyPI token belongs in GitHub.

Until the first successful upload, look for the pending publisher in the account's **Publishing** section. The **Projects** page can remain empty even with all the permissions configured. GitHub preview artifacts alone never create an index project.

Use `testpypi-<distribution>` for TestPyPI on the `main` branch and `pypi-<distribution>` for PyPI on tags matching `<directory>-v*`. See the [recipe catalog](../recipes/README.md) for the current names and environment bindings.

In [GitHub environments](https://github.com/Kerrigan29a/wheel-recipes/settings/environments), select only the corresponding branch or tag for each environment. Use [rulesets and environment protections](https://docs.pypi.org/trusted-publishers/security-model/) to restrict tag creation and changes to `main` and release workflows. Consider an independent reviewer for production.

In [Actions variables](https://github.com/Kerrigan29a/wheel-recipes/settings/variables/actions) set the repository variable `TESTPYPI_PROJECTS` to a comma-separated list of configured distribution names. An absent variable gives a build-only preview on `main`. Re-run **all jobs** for the original push after enabling a project to stage its first version. Production requires its own publisher, matching TestPyPI files and a new release tag.

## Release one project

Update the recipe's upstream version and pins. Review any plugin changes and refresh the [runtime digest](security.md#approve-the-launcher) in the recipe README after changing runtime settings or plugin bytes. For packaging changes to an existing version increase `revision` to make a distinct `.postN` release. If shared launcher code or package documentation changes the wheel bytes, bump the revision of each affected recipe explicitly. Wait for the push's TestPyPI job, inspect the files, and test the package in a clean environment.

Tag the commit that actually changed the recipe relative to its first parent. A tagged merge commit must include that recipe change. Use the recipe directory name, `-v`, and the exact wheel version including any packaging revision. This example assumes the current commit changed `recipes/demo/` for version `1.2.3` with `revision=1`.

```bash
git tag -a demo-v1.2.3.post1 -m "Release local-demo 1.2.3.post1"
git push origin refs/tags/demo-v1.2.3.post1
```

The [preparation script](../scripts/release.py) verifies downloads against the recipe pins, reconstructs all eligible wheels and checks [index release digests](https://docs.pypi.org/api/json/). It runs without a publishing identity. A failed build blocks that recipe. Other projects run on separate workers and can proceed. Existing files must match exactly. A retry sends only missing files. Unexpected files, digest conflicts and yanked files stop promotion. Re-run all jobs for a partial upload. Do not move a tag or reuse a filename for new bytes.

Only the upload job can request an OIDC token. It retrieves one verified project artifact by ID and passes its wheels to the [PyPA publisher](https://github.com/pypa/gh-action-pypi-publish) with attestations. Jobs use separate runners. An [attestation](https://docs.pypi.org/attestations/security-model/) identifies a publisher. Users can also [verify upstream bytes](security.md). A compromised authorized workflow or a malicious upstream release remains a risk.

## Local targets

The current Linux SDK tags `linux_x86_64` and `linux_aarch64` are outside [Warehouse's supported platform tags](https://github.com/pypi/warehouse/blob/main/warehouse/utils/wheel.py). Retain them for local builds until compatible Linux baselines are established. Set `local_only=True` on a recipe when redistribution or the [personal project default](https://docs.pypi.org/project-management/storage-limits/) of 100 MB per file prevents upload. Preparation reports skipped targets. A tag without an eligible target fails. Review the size policy and update the selector before enabling a larger project.
