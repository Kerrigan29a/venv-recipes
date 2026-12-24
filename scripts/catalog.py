"""Inspect one approved manager artifact and confirm index contents without credentials."""

import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
import zipfile
from email.message import Message
from email.parser import BytesParser
from pathlib import Path

from venv_recipes._sdk_tree import MIB, bounded
from venv_recipes.wheel import MAX_WHEEL, wheel_name

TEST = "test.pypi.org"
PRODUCTION = "pypi.org"
INDEXES = {"testpypi": TEST, "pypi": PRODUCTION}
DELAYS = (0, 2, 4, 8, 16, 30, 30, 30)
REQUEST_TIMEOUT = 30
CONFIRM_BUDGET = 180
RECIPE = r"[a-z][a-z0-9_-]*"
PROJECT = r"[a-z0-9]+(?:-[a-z0-9]+)*"
VERSION = r"[0-9]+(?:\.[0-9]+){1,3}(?:\.post[0-9]+)?"
SHA256 = r"[0-9a-f]{64}"


def recipe_dir(recipe: str) -> Path:
    if not re.fullmatch(RECIPE, recipe):
        raise ValueError("Invalid recipe directory")
    return Path("recipes") / recipe


def check_pin(recipe: str, project: str, version: str, digest: str) -> None:
    """Bind the wheel to its own reviewable requirement without running a recipe."""
    path = recipe_dir(recipe) / "requirements.txt"
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        raise ValueError(f"Missing regular pin file for {project}")
    with path.open(encoding="utf-8") as lock:
        if (
            lock.readline(512).rstrip("\n")
            != f"{project}=={version} --hash=sha256:{digest}"
        ):
            raise ValueError(f"Mismatched manager wheel pin for {project}")


def validate(project: str, version: str) -> None:
    if (
        not re.fullmatch(PROJECT, project)
        or project == "venv-recipes"
        or not re.fullmatch(VERSION, version)
    ):
        raise ValueError("Invalid catalog release plan")


def published(host: str, project: str, version: str) -> str | None:
    """Only a genuine 404 means a release is absent. Any unexpected file is a conflict."""
    validate(project, version)
    if host not in INDEXES.values():
        raise ValueError("Unexpected package index")
    url = f"https://{host}/pypi/{project}/{version}/json"
    try:
        with urllib.request.urlopen(url, timeout=REQUEST_TIMEOUT) as response:
            if response.url != url:
                raise ValueError(f"Unexpected redirect from {host}")
            release = json.loads(bounded(response, 4 * MIB))
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 404 and error.url == url:
            return None
        raise
    files = release["urls"]
    if (
        not isinstance(files, list)
        or len(files) != 1
        or files[0]["filename"] != wheel_name(project, version)
        or files[0]["yanked"] is not False
    ):
        raise ValueError(f"Unexpected or yanked release on {host} for {project}")
    digest = files[0]["digests"]["sha256"]
    if not isinstance(digest, str) or not re.fullmatch(SHA256, digest):
        raise ValueError(f"Invalid digest on {host} for {project}")
    return digest


def present(host: str, project: str, version: str, expected: str) -> bool:
    actual = published(host, project, version)
    if actual is None:
        return False
    if actual != expected:
        raise ValueError(f"Conflicting release on {host} for {project} {version}")
    return True


def inspect_wheel(directory: Path, project: str, version: str) -> str:
    """Check the only file allowed to reach a publisher, including its internal identity."""
    validate(project, version)
    path = directory / wheel_name(project, version)
    if (
        directory.is_symlink()
        or list(directory.iterdir()) != [path]
        or path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > MAX_WHEEL
    ):
        raise ValueError("Expected a single universal manager wheel up to 4 MiB")
    info = f"{project.replace('-', '_')}-{version}.dist-info"
    with zipfile.ZipFile(path) as wheel:

        def headers(filename: str, limit: int) -> Message:
            entries = [
                e
                for e in wheel.infolist()
                if e.filename.endswith(".dist-info/" + filename)
            ]
            if (
                len(entries) != 1
                or entries[0].filename != f"{info}/{filename}"
                or entries[0].file_size > limit
            ):
                raise ValueError(f"Unexpected {filename} for {path.name}")
            return BytesParser().parsebytes(wheel.read(entries[0]), headersonly=True)

        metadata = headers("METADATA", MIB)
        if metadata.get_all("Name") != [project] or metadata.get_all("Version") != [
            version
        ]:
            raise ValueError("Metadata does not match the release plan")
        tags = headers("WHEEL", 4096)
        if tags.get_all("Tag") != ["py3-none-any"] or tags.get_all(
            "Root-Is-Purelib"
        ) != ["true"]:
            raise ValueError("Expected a pure Python manager")
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def inspect(
    directory: Path, recipe: str, project: str, version: str, mode: str
) -> dict[str, str]:
    if mode not in {"preview", "stage", "release", "promote"}:
        raise ValueError("Invalid publication mode")
    sha = inspect_wheel(directory, project, version)
    check_pin(recipe, project, version, sha)
    staged = present(TEST, project, version, sha)
    if mode == "promote" and not staged:
        raise ValueError("Promotion requires the matching wheel on TestPyPI")
    outputs = {"expected": sha, "testpypi": "present" if staged else "missing"}
    if mode != "stage":
        outputs["pypi"] = (
            "present" if present(PRODUCTION, project, version, sha) else "missing"
        )
    return outputs


def confirm(index: str, project: str, version: str, expected: str) -> None:
    """Retry index propagation. Reject a conflicting release immediately."""
    host = INDEXES[index]
    if not re.fullmatch(SHA256, expected):
        raise ValueError("Invalid expected release digest")
    deadline = time.monotonic() + CONFIRM_BUDGET
    for delay in DELAYS:
        # Leave room for the next request and for the runner to report failure.
        if time.monotonic() + delay + REQUEST_TIMEOUT > deadline:
            break
        if delay:
            time.sleep(delay)
        if time.monotonic() + REQUEST_TIMEOUT > deadline:
            break
        try:
            if present(host, project, version, expected):
                print(
                    f"Confirmed {project} {version} on {host} with SHA-256 {expected}"
                )
                return
        except urllib.error.HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504):
                raise
        except urllib.error.URLError as error:
            if isinstance(error.reason, ssl.SSLError):
                raise
        except (TimeoutError, ConnectionError):
            continue
    raise RuntimeError(
        f"Could not confirm {project} {version} on {host}. "
        "Check the index and retry the verification job before repeating any upload."
    )


def main() -> None:
    env = os.environ
    project, version = env["PROJECT"], env["VERSION"]
    match sys.argv[1:]:
        case ["inspect"]:
            result = inspect(
                Path(env["RUNNER_TEMP"]) / "candidate",
                env["RECIPE"],
                project,
                version,
                env["MODE"],
            )
            with Path(env["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
                for key, value in result.items():
                    print(f"{key}={value}", file=out)
                    print(f"{project} {version} {key}={value}")
        case ["confirm", index] if index in INDEXES:
            confirm(index, project, version, env["EXPECTED"])
        case _:
            raise SystemExit("Expected inspect or confirm <testpypi|pypi>")


if __name__ == "__main__":
    main()
