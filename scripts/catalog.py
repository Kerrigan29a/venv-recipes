"""Inspect immutable build artifacts and confirm index contents without credentials."""

import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import zipfile
from email.parser import BytesParser
from pathlib import Path

from scripts.release import MAX_UPLOAD, PRODUCTION, TEST, index_files, missing_files
from wheel_recipes.platforms import index_platform

INDEXES = {"testpypi": TEST, "pypi": PRODUCTION}
DELAYS = (0, 2, 4, 8, 16, 30)


def filenames(project: str, version: str, targets: str) -> set[str]:
    tags = targets.split(",")
    if (
        not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", project)
        or project == "wheel-recipes"
        or not re.fullmatch(r"[0-9]+(\.[0-9]+){1,3}(\.post[0-9]+)?", version)
        or len(tags) != len(set(tags))
        or (tags != ["any"] and any(not index_platform(tag) for tag in tags))
    ):
        raise ValueError("Invalid catalog release plan")
    return {f"{project.replace('-', '_')}-{version}-py3-none-{tag}.whl" for tag in tags}


def inspect_wheels(
    directory: Path, project: str, version: str, targets: str
) -> dict[str, str]:
    """Bind the downloaded payload to the plan before passing it to a publisher."""
    names = filenames(project, version, targets)
    if names != {path.name for path in directory.iterdir()}:
        raise ValueError("Unexpected or missing wheel in the candidate artifact")
    metadata = f"{project.replace('-', '_')}-{version}.dist-info/METADATA"
    files = {}
    for name in sorted(names):
        path = directory / name
        limit = 4 * 1024 * 1024 if targets == "any" else MAX_UPLOAD
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
            raise ValueError(f"Invalid wheel or size for {name}")
        with zipfile.ZipFile(path) as wheel:
            members = [
                entry
                for entry in wheel.infolist()
                if entry.filename.endswith(".dist-info/METADATA")
            ]
            if (
                len(members) != 1
                or members[0].filename != metadata
                or members[0].file_size > 1024 * 1024
            ):
                raise ValueError(f"Unexpected metadata for {name}")
            headers = BytesParser().parsebytes(wheel.read(members[0]), headersonly=True)
            if headers.get_all("Name") != [project] or headers.get_all("Version") != [
                version
            ]:
                raise ValueError(f"Metadata does not match the release plan for {name}")
            if targets == "any":
                header = wheel.getinfo(metadata.removesuffix("METADATA") + "WHEEL")
                if header.file_size > 4096:
                    raise ValueError("Invalid downloader headers")
                tags = BytesParser().parsebytes(wheel.read(header), headersonly=True)
                if tags.get_all("Tag") != ["py3-none-any"] or tags.get_all(
                    "Root-Is-Purelib"
                ) != ["true"]:
                    raise ValueError("Expected a pure Python downloader")
        with path.open("rb") as source:
            files[name] = hashlib.file_digest(source, "sha256").hexdigest()
    return files


def check_downloader_pin(project: str, version: str, sha256: str) -> None:
    """Require the exact wheel approved in Git before either index sees it."""
    expected = f"{project}=={version} --hash=sha256:{sha256}"
    for path in Path("recipes").glob("*/requirements.txt"):
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            continue
        with path.open(encoding="utf-8") as lock:
            if lock.readline(512).rstrip("\n") == expected:
                return
    raise ValueError(f"Missing or mismatched downloader wheel pin for {project}")


def inspect(root: Path, project: str, version: str, targets: str) -> dict[str, str]:
    """Use the original artifact whenever the entire release is missing."""
    directory = root / "candidate"
    files = inspect_wheels(directory, project, version, targets)
    if targets == "any":
        check_downloader_pin(project, version, next(iter(files.values())))
    outputs = {"expected": json.dumps(files, separators=(",", ":"))}
    for index, host in INDEXES.items():
        existing = index_files(host, project, version)
        missing = missing_files(project, files, existing)
        print(
            f"{host} needs {len(missing)} of {len(files)} wheels for {project} {version}"
        )
        if not missing:
            outputs[index] = "none"
        elif missing == files.keys():
            outputs[index] = "all"
        else:
            outputs[index] = "subset"
            subset = root / index
            subset.mkdir()
            for name in missing:
                shutil.copyfile(directory / name, subset / name)
    return outputs


def confirm(
    index: str, project: str, version: str, targets: str, expected: dict[str, str]
) -> None:
    """Wait for index propagation. A conflicting file must stop promotion at once."""
    host = INDEXES[index]
    if filenames(project, version, targets) != expected.keys() or not all(
        re.fullmatch("[0-9a-f]{64}", digest) for digest in expected.values()
    ):
        raise ValueError("Invalid expected release digests")
    for delay in DELAYS:
        if delay:
            time.sleep(delay)
        try:
            actual = index_files(host, project, version)
        except urllib.error.HTTPError as error:
            if error.code != 429 and error.code < 500:
                raise
            continue
        except (urllib.error.URLError, TimeoutError):
            continue
        if not missing_files(project, expected, actual):
            print(
                f"Confirmed {len(expected)} wheel digests on {host} for {project} {version}"
            )
            return
    raise RuntimeError(f"Could not confirm the complete release on {host}")


def main() -> None:
    env = os.environ
    project, version, targets = env["PROJECT"], env["VERSION"], env["TARGETS"]
    match sys.argv[1:]:
        case ["inspect"]:
            result = inspect(Path(env["RUNNER_TEMP"]), project, version, targets)
            with Path(env["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
                for key, value in result.items():
                    print(f"{key}={value}", file=out)
        case ["confirm", index] if index in INDEXES:
            confirm(index, project, version, targets, json.loads(env["EXPECTED"]))
        case _:
            raise SystemExit("Expected inspect or confirm <testpypi|pypi>")


if __name__ == "__main__":
    main()
