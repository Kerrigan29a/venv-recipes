"""Prepare changed recipe wheels on a read-only GitHub Actions runner."""

import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from venv_recipes import SDK, Package, filename
from venv_recipes.build import build
from venv_recipes.loader import load
from venv_recipes.manager import manifest, measure, resolve_sdks, verify_manager
from venv_recipes.platforms import index_platform
from venv_recipes.sdk import wheel_parts
from venv_recipes.sources import MIB, bounded, digest, download
from venv_recipes.verify import verify

MAIN = "refs/heads/main"
ZERO = "0" * 40
TEST = "test.pypi.org"
PRODUCTION = "pypi.org"
MAX_UPLOAD = 100 * MIB
RECIPE = r"[a-z][a-z0-9_-]*"


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def changed_recipes(before: str, ref: str) -> list[Path]:
    """Compare both push endpoints, or the release commit with its first parent."""
    if not re.fullmatch("[0-9a-f]{40}", before):
        raise ValueError("Invalid push base")
    tag = re.fullmatch(rf"refs/tags/({RECIPE})-v[0-9][0-9.post]*", ref)
    if ref != MAIN:
        if not tag or before != ZERO:
            raise ValueError("Expected a new recipe release tag")
        git("merge-base", "--is-ancestor", "HEAD", "refs/remotes/origin/main")
        parents = git("rev-list", "--parents", "-n1", "HEAD").split()[1:]
        before = parents[0] if parents else ZERO

    if before == ZERO:
        names = git("ls-tree", "-r", "--name-only", "-z", "HEAD", "--", "recipes")
    else:
        # A rename contributes its new path. Deletions never withdraw a release.
        names = git(
            "diff",
            "--no-renames",
            "--diff-filter=AMDT",
            "--name-only",
            "-z",
            before,
            "HEAD",
            "--",
            "recipes",
        )
    paths = sorted(
        {
            Path(name).parent / "recipe.py"
            for name in names.split("\0")
            if re.fullmatch(
                rf"recipes/{RECIPE}/(recipe\.py|plugin\.py|README\.md)", name
            )
            and (Path(name).parent / "recipe.py").is_file()
        }
    )
    if tag:
        selected = Path("recipes") / tag[1] / "recipe.py"
        if selected not in paths:
            raise ValueError("Tag a commit that changed the selected recipe")
        return [selected]
    return paths


def load_recipe(path: Path, ref: str) -> Package:
    package = load(path)
    if package.name == "venv-recipes":
        raise ValueError("The generator is outside the recipe release workflow")
    expected = f"refs/tags/{path.parent.name}-v{package.wheel_version}"
    if ref not in (MAIN, expected):
        raise ValueError(f"Expected tag {expected}")
    return package


def platforms(package: Package) -> list[str]:
    tags = []
    if package.local_only:
        print(f"::notice::{package.name} is marked for local builds only")
        return []
    if package.manager:
        return ["any"]
    for tag in package.targets:
        if index_platform(tag):
            tags.append(tag)
        else:
            print(f"::notice::{package.name} {tag} is a local wheel target")
    return tags


def build_verified(
    package: Package, tags: list[str], directory: Path, output: Path
) -> dict[str, str]:
    output.mkdir()
    files = {}
    for tag, (wheel, sha) in zip(
        tags, build(package, tags, directory, output), strict=True
    ):
        if wheel != output / wheel_parts(package, tag)[2]:
            raise ValueError(f"Unexpected wheel for {tag}")
        if wheel.stat().st_size > MAX_UPLOAD:
            raise ValueError(f"Wheel exceeds the upload limit for {wheel.name}")
        if tag == "any":
            if not package.manager or not package.readme:
                raise ValueError("Expected a documented manager")
            actual = verify_manager(wheel, digest(manifest(package)), package.readme)
        else:
            target = package.targets[tag]
            archive = directory / filename(target.url)
            actual = verify_bundled(package, tag, wheel, archive, directory)
        if actual != sha:
            raise ValueError(f"Reconstruction failed for {wheel.name}")
        print(f"{sha}  {wheel.name}")
        files[wheel.name] = sha
    if set(output.iterdir()) != {output / name for name in files}:
        raise ValueError("Unexpected files in wheel directory")
    return files


def verify_bundled(
    package: Package, tag: str, wheel: Path, archive: Path, directory: Path
) -> str:
    target = package.targets[tag]
    if isinstance(target, SDK):
        actual = verify(
            wheel,
            archive,
            readme=package.readme,
            runtime_sha256=package.runtime_sha256,
            sdk=target.commands,
            sha256=target.sha256,
        )
    elif package.checksums:
        sums = directory / filename(package.checksums.url)
        actual = verify(
            wheel,
            archive,
            target.binary,
            readme=package.readme,
            runtime_sha256=package.runtime_sha256,
            checksums=sums,
        )
    else:
        actual = verify(
            wheel,
            archive,
            target.binary,
            readme=package.readme,
            runtime_sha256=package.runtime_sha256,
            sha256=target.sha256,
        )
    return actual


def index_files(host: str, project: str, version: str) -> dict[str, str]:
    if host not in (TEST, PRODUCTION):
        raise ValueError("Unexpected package index")
    url = f"https://{host}/pypi/{project}/{version}/json"
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            if response.url != url:
                raise ValueError(f"Unexpected redirect from {host}")
            release = json.loads(bounded(response, 4 * MIB))
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 404 and error.url == url:
            return {}
        raise
    files = {}
    for item in release["urls"]:
        name = item["filename"]
        if item["yanked"] or name in files:
            raise ValueError(f"Yanked or duplicate file on {host} for {project}")
        files[name] = item["digests"]["sha256"]
    return files


def published(host: str, package: Package) -> dict[str, str]:
    return index_files(host, package.name, package.wheel_version)


def missing_files(
    project: str, files: dict[str, str], existing: dict[str, str]
) -> set[str]:
    if not existing.items() <= files.items():
        raise ValueError(
            f"Conflicting release for {project}. Bump version or revision."
        )
    return files.keys() - existing.keys()


def pending(package: Package, files: dict[str, str], production: bool) -> set[str]:
    """Retry partial releases only if every previously uploaded byte agrees."""
    tested = published(TEST, package)
    if production and tested != files:
        raise ValueError("The complete set of wheel hashes must match TestPyPI")
    existing = published(PRODUCTION, package) if production else tested
    return missing_files(package.name, files, existing)


def plan(before: str, ref: str, promote: str = "") -> list[dict[str, str]]:
    if promote and (before != ZERO or ref != MAIN):
        raise ValueError("Manual promotion requires the catalog on main")
    projects = []
    seen = set()
    for path in changed_recipes(before, ref):
        package = load_recipe(path, ref)
        if package.name in seen:
            raise ValueError(f"Multiple recipes for {package.name}")
        seen.add(package.name)
        if tags := platforms(package):
            projects.append(
                {
                    "recipe": path.parent.name,
                    "project": package.name,
                    "version": package.wheel_version,
                    "targets": ",".join(tags),
                }
            )
        elif ref != MAIN:
            raise ValueError(f"No publishable targets for {package.name}")
    if promote:
        selected = [
            item
            for item in projects
            if promote == f"{item['project']}=={item['version']}"
        ]
        if len(selected) != 1:
            raise ValueError("Expected one eligible project==version from the catalog")
        return selected
    return projects


def prepare(
    package: Package,
    ref: str,
    enabled: set[str],
    output: Path,
    promote: str = "",
) -> str:
    if promote and (
        ref != MAIN or promote != f"{package.name}=={package.wheel_version}"
    ):
        raise ValueError("Promotion does not match the selected release")
    tags = platforms(package)
    with tempfile.TemporaryDirectory() as temp:
        if package.manager and not promote:
            manager = package.manager
            for target in resolve_sdks(manager, list(manager.targets)):
                verified = measure(target, manager.redirect_hosts, None)
                print(
                    f"Verified {target.version} on {target.tag} with receipt {verified.receipt_sha256}"
                )
        elif not package.manager:
            download(package, tags, Path(temp))
        files = build_verified(package, tags, Path(temp), output)
    if promote:
        # A manager can be reproduced without downloading a newer upstream SDK.
        # The catalog jobs recheck these exact bytes before using the PyPI token.
        if published(TEST, package) != files:
            raise ValueError("The complete set of wheel hashes must match TestPyPI")
        return "preview"
    if ref == MAIN and package.name not in enabled:
        print(f"::notice::{package.name} verified. Staging the complete wheel set.")
        return "preview"
    missing = pending(package, files, ref != MAIN)
    for name in files.keys() - missing:
        (output / name).unlink()
    if not missing:
        print(f"::notice::{package.name} {package.wheel_version} already matches")
        return "unchanged"
    return "publish"


def main() -> None:
    env = os.environ
    ref = env["GITHUB_REF"]
    promote = env.get("PROMOTE", "")
    if promote and env.get("GITHUB_EVENT_NAME") != "workflow_dispatch":
        raise ValueError("Promotion requires an explicit manual workflow run")
    if "PUSH_BEFORE" in env:
        if promote and env.get("PUBLISH_ON_MERGE") != "true":
            raise ValueError("Promotion requires the active catalog token workflow")
        projects = plan(env["PUSH_BEFORE"], ref, promote)
        result = f"projects={json.dumps(projects)}"
    else:
        recipe = env["RECIPE"]
        if not re.fullmatch(RECIPE, recipe):
            raise ValueError("Invalid recipe filename")
        package = load_recipe(Path("recipes") / recipe / "recipe.py", ref)
        if package.name != env["PROJECT"]:
            raise ValueError("Changed project name after planning")
        kind = prepare(
            package,
            ref,
            {name.strip() for name in env.get("TESTPYPI_PROJECTS", "").split(",")},
            Path(env["RUNNER_TEMP"]) / "release",
            promote,
        )
        result = f"kind={kind}"
    with Path(env["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
        print(result, file=out)


if __name__ == "__main__":
    main()
