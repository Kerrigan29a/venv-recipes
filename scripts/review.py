"""Propose a catalog release offline. Emit a reviewable diff and never write approvals."""

import difflib
import io
import re
import sys
import zipfile
from dataclasses import replace
from email.parser import BytesParser
from pathlib import Path

from scripts.catalog import SHA256, VERSION
from venv_recipes import Package
from venv_recipes.loader import load
from venv_recipes.manager import manifest, render_manager
from venv_recipes.wheel import digest, wheel_name


def description(package: Package) -> str:
    """Refresh only this manager's release references. Preserve upstream versions."""
    if not package.readme:
        raise ValueError(f"Missing package README for {package.name}")
    name, version = package.name, package.wheel_version
    wheel = wheel_name(name, version)
    text = package.readme
    for pattern, expected in (
        (rf"(?<![\w-]){re.escape(name)}=={VERSION}\b", f"{name}=={version}"),
        (rf"(?<![\w-]){name.replace('-', '_')}-{VERSION}-py3-none-any\.whl", wheel),
        (
            rf"--manifest-sha256 {SHA256}\b",
            f"--manifest-sha256 {digest(manifest(package))}",
        ),
    ):
        text, count = re.subn(pattern, expected, text)
        if not count:
            raise ValueError(f"Missing release example for {name}. Expected {expected}")
    return text


def register_scripts(owner: str, data: bytes, owners: dict[str, str]) -> None:
    """One shared scripts directory, including on case-insensitive hosts."""
    for line in data.decode().splitlines():
        command, sep, _ = line.partition(" = ")
        if sep:
            previous = owners.get(command.casefold())
            if previous is not None:
                raise ValueError(
                    f"Command {command} belongs to both {previous} and {owner}"
                )
            owners[command.casefold()] = owner


def check_dependencies(metadata: bytes, pins: str) -> None:
    """Match reviewed dependency pins, including decoder markers, to the built wheel."""
    headers = BytesParser().parsebytes(metadata, headersonly=True)
    required = set(headers.get_all("Requires-Dist", []))
    # ansi-footer also requires wcwidth. Keep the approved pin in the user's lock.
    required.add("wcwidth==0.8.5")
    for line in re.sub(r"[ \t]*\\\n[ \t]+", " ", pins).splitlines():
        spec, _, hashes = line.partition(" --hash=")
        spec = spec.replace(" ; ", "; ")
        if spec not in required or not re.fullmatch(
            rf"sha256:{SHA256}(?: --hash=sha256:{SHA256})*", hashes
        ):
            raise ValueError(
                f"Unexpected or unhashed dependency for {headers['Name']}: {spec}"
            )
        required.remove(spec)
    if required:
        raise ValueError(
            f"Missing approved dependencies for {headers['Name']}: {sorted(required)}"
        )


def catalog_entry(text: str, folder: str, package: Package) -> str:
    """Keep the human-written project name, platform notes and command list."""
    name, version = package.name, package.wheel_version
    link = f"]({folder}/README.md) | "
    release = (
        f"`{name}` {version} · [TestPyPI](https://test.pypi.org/project/{name}/{version}/) "
        f"· [Check PyPI](https://pypi.org/project/{name}/{version}/)"
    )
    text, count = re.subn(re.escape(link) + r"[^|\n]+(?= \|)", link + release, text)
    if count != 1:
        raise ValueError(f"Expected one catalog row for {folder}")
    return text


def review(root: Path) -> str:
    """Rebuild the proposed README first, then compute the corresponding wheel pin."""
    changes: list[str] = []
    owners: dict[str, str] = {}
    catalog = root / "README.md"
    rows = catalog.read_text(encoding="utf-8")

    def compare(path: Path, expected: str) -> None:
        actual = path.read_text(encoding="utf-8")
        name = path.as_posix()
        changes.extend(
            difflib.unified_diff(
                actual.splitlines(True),
                expected.splitlines(True),
                f"a/{name}",
                f"b/{name}",
            )
        )

    for path in sorted(root.glob("*/recipe.py")):
        folder = path.parent
        package = load(path)
        if package.local_only:
            continue
        text = description(package)
        compare(folder / "README.md", text)
        name, wheel = render_manager(replace(package, readme=text))
        prefix = name.removesuffix("-py3-none-any.whl") + ".dist-info/"
        pin = folder / "requirements.txt"
        if pin.is_symlink() or not pin.is_file():
            raise ValueError(f"Missing regular pin file for {package.name}")
        deps = pin.read_text(encoding="utf-8").partition("\n")[2]
        with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
            register_scripts(
                folder.name, archive.read(prefix + "entry_points.txt"), owners
            )
            check_dependencies(archive.read(prefix + "METADATA"), deps)
        compare(
            pin,
            f"{package.name}=={package.wheel_version} --hash=sha256:{digest(wheel)}\n{deps}",
        )
        rows = catalog_entry(rows, folder.name, package)
    compare(catalog, rows)
    return "".join(changes)


if __name__ == "__main__":
    try:
        diff = review(Path("recipes"))
    except ValueError as error:
        sys.exit(str(error))
    if diff:
        sys.stdout.write(diff)
        sys.exit(1)
