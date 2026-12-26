"""Plan changes offline, then verify each intended manager on an unprivileged runner."""

import json
import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

from scripts.catalog import (
    PRODUCTION,
    PROJECT,
    RECIPE,
    SHA256,
    TEST,
    VERSION,
    check_pin,
    present,
    recipe_dir,
    validate,
)
from venv_recipes import Package
from venv_recipes.loader import load
from venv_recipes.manager import (
    build,
    manifest,
    measure,
    render_manager,
    resolve_sdks,
    verify_manager,
)
from venv_recipes.wheel import digest

MAIN = "refs/heads/main"
ZERO = "0" * 40


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def intent(
    event: str,
    ref: str,
    setting: str,
    merged: bool,
    message: str,
    promote: str,
) -> str:
    """Resolve the destination once. Credentialed jobs enforce their own event gates."""
    if setting not in ("true", "false", ""):
        raise ValueError("Invalid PUBLISH_ON_MERGE setting")
    if event == "workflow_dispatch" and ref == MAIN:
        if not promote:
            return "preview"
        if setting != "true":
            raise ValueError("Promotion requires the active catalog token workflow")
        return "promote"
    if event != "push" or promote:
        raise ValueError("Expected a push or an explicit manual workflow run on main")
    if not setting:
        return "trusted"
    if ref != MAIN:
        raise ValueError("Catalog tokens require main")
    if setting == "false" or not merged:
        return "preview"
    if not message or "[testpypi-only]" in message.lower():
        return "stage"
    return "release"


def base_pins(before: str) -> dict[str, tuple[str, str]]:
    """Read approved identities from Git without executing the base revision."""
    if before == ZERO:
        return {}
    pins = {}
    paths = git("ls-tree", "-r", "--name-only", "-z", before, "--", "recipes")
    for path in paths.split("\0"):
        if not re.fullmatch(rf"recipes/{RECIPE}/requirements\.txt", path):
            continue
        first = git("show", f"{before}:{path}").partition("\n")[0]
        pin = re.fullmatch(rf"({PROJECT})==({VERSION}) --hash=sha256:({SHA256})", first)
        if not pin or pin[1] in pins:
            raise ValueError(f"Invalid or duplicate base pin in {path}")
        pins[pin[1]] = (pin[2], pin[3])
    return pins


def _release_candidates(
    tag: re.Match[str] | None, promote: str
) -> Iterator[tuple[str, Package]]:
    """Tags select a recipe before loading code. Promotions select a declared package."""
    seen = set()
    for path in sorted(Path("recipes").glob("*/recipe.py")):
        recipe = path.parent.name
        if tag and recipe != tag["recipe"]:
            continue
        package = load(recipe_dir(recipe))
        name, version = package.name, package.wheel_version
        validate(name, version)
        if name in seen:
            raise ValueError(f"Multiple recipes for {name}")
        seen.add(name)
        if package.local_only or (promote and promote != f"{name}=={version}"):
            continue
        if tag and tag["version"] != version:
            raise ValueError(f"Expected tag {recipe}-v{version}")
        yield recipe, package


def plan(before: str, ref: str, promote: str = "") -> list[dict[str, str]]:
    if not re.fullmatch("[0-9a-f]{40}", before):
        raise ValueError("Invalid push base")
    if promote and (before != ZERO or ref != MAIN):
        raise ValueError("Manual promotion requires the catalog on main")
    tag = re.fullmatch(rf"refs/tags/(?P<recipe>{RECIPE})-v(?P<version>{VERSION})", ref)
    if ref != MAIN:
        if not tag or before != ZERO:
            raise ValueError("Expected a new recipe release tag")
        git("merge-base", "--is-ancestor", "HEAD", "refs/remotes/origin/main")
        parents = git("rev-list", "--parents", "-n1", "HEAD").split()[1:]
        before = parents[0] if parents else ZERO

    previous = base_pins(before)
    projects = []
    errors = []
    for recipe, package in _release_candidates(tag, promote):
        name, version = package.name, package.wheel_version
        _, data = render_manager(package)
        sha = digest(data)
        prior = previous.get(name)
        try:
            if prior and version == prior[0] and sha != prior[1]:
                raise ValueError(f"{name} changed without a new version or revision")
            check_pin(recipe, name, version, sha)
        except ValueError as error:
            errors.append(str(error))
            continue
        if prior == (version, sha):
            continue
        projects.append({"recipe": recipe, "project": name, "version": version})

    if errors:
        raise ValueError("Review all affected managers:\n" + "\n".join(errors))
    if (promote or tag) and len(projects) != 1:
        raise ValueError(
            "Expected one eligible release from a changed recipe or exact promotion"
        )
    return projects


def prepare(
    package: Package, recipe: str, mode: str, output: Path, ref: str, enabled: set[str]
) -> str:
    """Rebuild and compare the manager before any live upstream validation."""
    name, version = package.name, package.wheel_version
    validate(name, version)
    if (
        mode not in {"preview", "stage", "release", "promote", "trusted"}
        or package.local_only
    ):
        raise ValueError("Invalid publication mode or local recipe")
    if ref != MAIN and (mode != "trusted" or ref != f"refs/tags/{recipe}-v{version}"):
        raise ValueError("Unexpected release tag")
    wheel, sha = build(package, output)
    check_pin(recipe, name, version, sha)
    if (
        not package.readme
        or verify_manager(wheel, digest(manifest(package)), package.readme) != sha
        or list(output.iterdir()) != [wheel]
    ):
        raise ValueError(f"Reconstruction failed for {wheel.name}")
    print(f"{sha}  {wheel.name}")

    promotion = mode == "promote" or ref != MAIN
    staged = present(TEST, name, version, sha)
    if promotion and not staged:
        raise ValueError("Promotion requires the matching wheel on TestPyPI")
    if not staged or mode == "preview":
        manager = package.manager
        for target in resolve_sdks(manager, list(manager.targets)):
            verified = measure(target, manager.redirect_hosts, None)
            print(
                f"Verified {target.version} on {target.tag} with receipt {verified.receipt_sha256}"
            )

    if mode != "trusted" or (ref == MAIN and name not in enabled):
        return "candidate"
    exists = present(PRODUCTION, name, version, sha) if promotion else staged
    return "unchanged" if exists else "publish"


def main() -> None:
    env = os.environ
    ref = env["GITHUB_REF"]
    if "PUSH_BEFORE" in env:
        promote = env.get("PROMOTE", "")
        mode = intent(
            env["GITHUB_EVENT_NAME"],
            ref,
            env.get("PUBLISH_ON_MERGE", ""),
            env.get("MERGED") == "true",
            env.get("COMMIT_MESSAGE", ""),
            promote,
        )
        projects = plan(env["PUSH_BEFORE"], ref, promote)
        result = f"mode={mode}\nprojects={json.dumps(projects)}"
    else:
        recipe = env["RECIPE"]
        package = load(recipe_dir(recipe))
        if (package.name, package.wheel_version) != (env["PROJECT"], env["VERSION"]):
            raise ValueError("Release identity changed after planning")
        kind = prepare(
            package,
            recipe,
            env["MODE"],
            Path(env["RUNNER_TEMP"]) / "release",
            ref,
            {name.strip() for name in env.get("TESTPYPI_PROJECTS", "").split(",")},
        )
        result = f"kind={kind}"
    with Path(env["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
        print(result, file=out)


if __name__ == "__main__":
    main()
