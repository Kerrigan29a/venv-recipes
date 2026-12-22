# Run your own catalog with GitHub Actions and PyPI

Use one GitHub repository to publish a separate PyPI project for each recipe. Both models build from pinned releases and check TestPyPI before uploading to PyPI. Choose one model for the repository.

| Decision | [Account tokens](#account-tokens) | [Trusted Publishing](#trusted-publishing) |
|---|---|---|
| Best fit | Add new packages through pull requests alone | Limit publishing authority to specific projects |
| Setup | Two dedicated accounts and two long-lived tokens | Register each distribution once on each index |
| TestPyPI | Merge a recipe change into `main` | Push a change to `main` for a listed distribution |
| PyPI | Automatically after TestPyPI verification | Push a release tag after staging |
| [PyPI attestations](https://docs.pypi.org/attestations/producing-attestations/) | Unavailable | Included |

[PyPI recommends Trusted Publishing](https://docs.pypi.org/publishing/publishing-to-pypi/). Choose account tokens when you want to add new packages entirely through pull requests. Both indexes are public.

## Prepare your repository

1. [Fork the repository](https://docs.github.com/en/pull-requests/how-tos/work-with-forks/fork-a-repo) into your GitHub account or organization. Use `main` as the default branch. Keep [publish.yml](../.github/workflows/publish.yml) and [catalog.yml](../.github/workflows/catalog.yml) in `.github/workflows/`. Check that your [GitHub plan supports environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) for the repository's visibility.
2. In **Settings → Secrets and variables → Actions → Variables**, create the [repository variable](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-variables) `PUBLISH_ON_MERGE` with value `false`. This pauses both models. Deleting the variable selects Trusted Publishing.
3. Review the workflows, recipes and plugins before enabling GitHub Actions. Protect `main` and restrict who can change workflows. In **Actions**, enable workflows if prompted. Always target your own repository when opening pull requests.

## Protect the publishing branch

Before adding secrets, create a [ruleset for `main`](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets). Require pull requests, successful CI and CodeQL results. Block deletions and force pushes. Let the checks run once before making them mandatory. A solo maintainer can require a PR with zero approvals. This still lets a writer merge their own change. Require an independent review when another maintainer is available, especially for changes to workflows, the builder or executable recipes.

In [Actions settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository), require full commit SHAs for actions. Keep the default token read-only and prevent workflows from approving PRs. Review changes to reusable workflows separately.

In **Advanced Security**, enable private vulnerability reporting, secret scanning with push protection, the dependency graph, Dependabot alerts and security updates. Use [CodeQL default setup](https://docs.github.com/en/code-security/code-scanning/enabling-code-scanning/configuring-default-setup-for-code-scanning) for Python and GitHub Actions. Start with **High or higher** for security alerts and **Only errors** for standard alerts. Check which dependencies the graph actually lists. [Dependabot](https://docs.github.com/en/code-security/reference/supply-chain-security/supported-ecosystems-and-repositories) can propose updates to `uv` dependencies and GitHub Actions. It does not track arbitrary download URLs in Python recipes. Review upstream releases and pins separately.

## Make the catalog yours

Clone your copy and remove any recipe directories you do not plan to maintain. Check [permission to redistribute the packaging code](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) and the license of each upstream binary. Keep [the catalog](../recipes/README.md) in sync with your recipes.

- Pick a [distribution name](https://docs.pypi.org/project-management/choosing-a-name/) you control or can register on **both** indexes. A fork gives you no rights to the original PyPI names. Set `Package.name` in the [recipe](recipes.md), then update wheel filenames, cleanup commands, tests and package documentation.
- Replace `https://github.com/Kerrigan29a/venv-recipes` with your repository URL in [pyproject.toml](../pyproject.toml), [venv_recipes/runtime.py](../venv_recipes/runtime.py) and the package READMEs you keep. Leave the upstream download and checksum URLs intact. The verifier reconstructs these metadata bytes, so use a trusted copy of your own generator for verification.
- For a wrapped command or SDK, recompute the [runtime digest](security.md#approve-the-launcher) after renaming it. Put the result in that recipe's README wherever it supplies `--runtime-sha256`.
- For an [SDK manager](recipes.md#sdk-managers), update the manifest digest, rebuild the wheel and refresh the first line of the recipe's `requirements.txt`. A changed project name or source URL changes the wheel bytes.

For example, if your recipe lives in `recipes/demo/`, run these commands from the repository root. They use uv to select Python 3.14. You can also use an existing Python 3.11 or newer. The first command executes the trusted recipe.

```bash
uv run --no-project --python 3.14 python -m venv_recipes runtime-hash recipes/demo
# Update the digest in recipes/demo/README.md before running the tests.
uv run --no-project --python 3.14 python -m unittest discover -s tests -v
```

## Rehearse without uploading

Merge the setup changes into your own `main` while publication is paused. Choose **Actions → Check and publish changed recipes → Run workflow → main**. Leave **promote** empty. This [manual run](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) previews the entire eligible catalog without PyPI credentials. An explicit [promotion](publishing.md#stop-at-testpypi) requires the active account-token model and a complete TestPyPI release.

Expect successful checks, preparation and inspection for each eligible distribution, with both upload jobs skipped. Anyone with repository read access can [download the artifacts](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts). A preview checks public index records and cannot test upload credentials. If there are no artifacts, check [local-only targets](publishing.md#local-targets).

Enabling publication leaves earlier previews untouched. For the first release, merge a new change to `recipe.py`, `plugin.py` or the recipe's own `README.md`. A catalog table edit alone selects no packages.

## Connect your accounts

When you are ready to publish, sign in to [TestPyPI](https://test.pypi.org/) and [PyPI](https://pypi.org/) separately. Verify your email and set up two-factor authentication on each account. [TestPyPI](https://packaging.python.org/en/latest/guides/using-testpypi/) has its own accounts and project names. Follow just one of the two sections below.

### Account tokens

1. Use one account on each index dedicated to this catalog. Create a separate [TestPyPI token](https://test.pypi.org/manage/account/token/) and [PyPI token](https://pypi.org/manage/account/token/) with scope **Entire account**. Each token can publish to every current and future project its account manages. A project-scoped token cannot create a new project.
2. In **Settings → Environments → New environment**, create the two [environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) below. For each, use **Selected branches and tags** and allow only the **branch** `main`. Leave required reviewers off for unattended releases.

| Environment | Environment secret | Value |
|---|---|---|
| `catalog-testpypi` | `TESTPYPI_API_TOKEN` | Complete TestPyPI token, including `pypi-` |
| `catalog-pypi` | `PYPI_API_TOKEN` | Complete PyPI token, including `pypi-` |

3. Use **Add environment secret** inside each environment. Keep the token out of Git, logs, Actions variables and repository-wide secrets. Any workflow on an allowed branch could request that environment.
4. Set `PUBLISH_ON_MERGE` to `true`. Merge a pull request that adds or [changes a recipe](publishing.md#prepare-the-pull-request). Watch `testpypi`, `verify-testpypi`, `pypi` and `verify-pypi` in order. Future recipes use the same two environments.

### Trusted Publishing

Use this model for short-lived credentials issued through OpenID Connect (OIDC). The following example uses directory `recipes/demo/`, distribution `acme-demo`, upstream version `1.2.3` and `revision=1`. Substitute your own values.

1. In **Settings → Environments**, create `testpypi-<distribution>` and `pypi-<distribution>`. The tag pattern uses the recipe directory, `<directory>-v*`. Apply the corresponding deployment rules and restrict who can create release tags.

| Index | Environment | Allowed ref |
|---|---|---|
| TestPyPI | `testpypi-acme-demo` | Branch `main` |
| PyPI | `pypi-acme-demo` | Tag `demo-v*` |

2. For a new name, add a [pending GitHub publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) on [TestPyPI](https://test.pypi.org/manage/account/publishing/) and [PyPI](https://pypi.org/manage/account/publishing/). For a project you already own, use its [Publishing settings](https://docs.pypi.org/trusted-publishers/adding-a-publisher/). Enter the distribution name, your GitHub owner, your repository name, the workflow filename **`publish.yml`** and the exact environment for that index. A pending publisher does not reserve the name.
3. Set the repository variable `TESTPYPI_PROJECTS` to `acme-demo`. For multiple projects use comma-separated distribution names. Delete `PUBLISH_ON_MERGE` to enable this model. No long-lived PyPI tokens are needed.
4. Push a recipe change to `main`, for example by merging a pull request. Confirm the full release on TestPyPI. Unlisted distributions get previews on `main`. The list controls staging only.
5. Tag the exact commit on `main` that changed the recipe relative to its first parent. Use the **directory name** and full **wheel version**. Set `RELEASE_COMMIT` to the commit SHA shown on the successful TestPyPI run.

```bash
git fetch origin main
git tag -a demo-v1.2.3.post1 "${RELEASE_COMMIT:?}" -m "Release acme-demo 1.2.3.post1"
git push origin refs/tags/demo-v1.2.3.post1
```

The tag run rebuilds the wheels and compares all filenames and SHA-256 digests with TestPyPI before uploading to PyPI. Repeat the publisher setup only when adding a distribution.

## Verify or pause publication

Check **Your projects** on both indexes after the first real upload. Compare the release filenames and SHA-256 values with the build log. A GitHub artifact alone creates no index project. See [partial release recovery](publishing.md#recover-a-partial-release) for retries.

To switch models, set `PUBLISH_ON_MERGE=false` first and review any runs already in progress. Revoke unused account tokens and remove their environment secrets, or remove obsolete trusted publishers on both indexes. Enable the new model only after configuring its environments.
