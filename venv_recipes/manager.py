"""Build, inspect and reproduce a pure Python tool manager without executing it."""

import io
import json
import os
import tempfile
import zipfile
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from . import Manager, Package, Runtime, filename, require
from ._download import inventory_receipt, receive
from ._progress import Progress
from ._releases import exact_version, sha256
from ._sdk_policy import Target
from ._sdk_tree import MIB, bounded
from .wheel import MAX_WHEEL, digest, pack, wheel_name

SOURCE = "https://github.com/Kerrigan29a/venv-recipes"
SCHEMA = 4
_RUNTIME_FILES = (
    "_runtime.py",
    "_storage.py",
    "archives.py",
    "_sdk_tree.py",
    "_download.py",
    "_transfer.py",
    "_progress.py",
    "_terminal.py",
    "_releases.py",
    "_sdk_policy.py",
    "_selection.py",
    "_commands.py",
    "_parallel.py",
    "_platforms.py",
    "_binary.py",
)


def module_name(name: str) -> str:
    return "_venv_recipes_" + name.replace("-", "_")


def measure(
    target: Target,
    hosts: tuple[str, ...],
    directory: Path | None,
    progress: Progress | None = None,
) -> Target:
    """Derive a stable receipt from the approved archive without running the SDK."""
    source = directory / filename(target.url) if directory is not None else None
    with tempfile.TemporaryFile() as archive:
        receive(target, hosts, source, archive, progress)
        receipt = digest(inventory_receipt(target, archive, progress=progress))
    return replace(target, receipt_sha256=receipt)


def resolve_sdks(
    manager: Manager,
    tags: Sequence[str],
    version: str | None = None,
    expected: str | None = None,
    offline: bool = False,
) -> list[Target]:
    """Resolve the same release for all targets, or use one independent offline pin."""
    selectors = [*manager.targets, *manager.archives]
    if not tags or any(tag not in selectors for tag in tags):
        raise ValueError(f"Choose from: {', '.join(selectors)}")
    if expected is not None:
        sha256(expected)
        if len(tags) != 1:
            raise ValueError("An archive SHA-256 requires one platform")
    if offline:
        if not version or version == "stable" or expected is None:
            raise ValueError(
                "Local manager inputs require --sdk-version VERSION and --sha256 HASH"
            )
        return [manager.target(tags[0], exact_version(version), expected)]
    release = manager.source.resolve(version or "stable")
    return [manager.resolve(tag, release, expected) for tag in tags]


def save_sdk(
    manager: Manager,
    target: Target,
    output: Path,
    directory: Path | None,
    progress: Progress | None = None,
) -> tuple[Path, str]:
    """Save a verified upstream archive without overwriting an existing file."""
    name = filename(target.url)
    dest = output / name
    output.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise FileExistsError(f"File already exists: {dest}")
    source = directory / name if directory is not None else None
    with tempfile.TemporaryDirectory(dir=output) as temp:
        path = Path(temp) / name
        with path.open("x+b") as file:
            receive(target, manager.redirect_hosts, source, file, progress)
        os.link(path, dest)
    return dest, target.sha256


def manifest(package: Package) -> bytes:
    """Bind the manager version, release provider, templates and launcher policy."""
    spec = {
        "schema": SCHEMA,
        "package": package.name,
        "version": package.version,
        "revision": package.revision,
        "upstream_license": package.license,
        "runtime": package.runtime.manifest(),
        "manager": package.manager.settings(),
    }
    return (json.dumps(spec, indent=2, sort_keys=True) + "\n").encode()


def _entry_points(
    package: Package, module: str, commands: Sequence[str]
) -> tuple[bytes, bytes]:
    """Generate the Python functions and their matching console scripts together."""
    settings = json.dumps(
        package.runtime.settings(), sort_keys=True, separators=(",", ":")
    )
    policy = json.dumps(
        package.manager.settings(), sort_keys=True, separators=(",", ":")
    )
    source = (
        "from ._commands import Commands\n"
        "from ._sdk_policy import Manager\n"
        "from ._runtime import Launcher\n\n"
        f"_launcher = Launcher.from_settings({package.name!r}, "
        f"{settings!r}, {package.runtime.plugin is not None})\n"
        f"_commands = Commands(_launcher, Manager.from_settings({policy!r}))\n"
        "\n\ndef manage():\n    return _commands.run()\n"
        "\n\ndef cleanup():\n    _launcher.clean()\n"
    )
    scripts = [
        "[console_scripts]",
        f"{package.name} = {module}:manage",
        f"{package.name}-clean = {module}:cleanup",
    ]
    for i, command in enumerate(commands):
        scripts.append(f"{command} = {module}:run_{i}")
        source += f"\n\ndef run_{i}():\n    return _commands.run({command!r})\n"
    return source.encode(), ("\n".join(scripts) + "\n").encode()


def render_manager(package: Package) -> tuple[str, bytes]:
    raw = manifest(package)
    if len(raw) > MIB:
        raise ValueError("Manager manifest exceeds 1 MiB")
    if package.readme is None:
        raise ValueError("A manager requires a README describing first use")
    manager = package.manager
    name = wheel_name(package.name, package.wheel_version)
    stem = name.removesuffix("-py3-none-any.whl")
    module = module_name(package.name)
    info = f"{stem}.dist-info"
    commands = sorted({cmd for sdk in manager.targets.values() for cmd in sdk.commands})
    source, scripts = _entry_points(package, module, commands)

    requirements = "Requires-Dist: ansi-footer==0.8.0\n"
    if any(t.archive.endswith(".tar.zst") for t in manager.targets.values()):
        requirements += (
            'Requires-Dist: backports.zstd==1.3.0; python_version < "3.10"\n'
            'Requires-Dist: backports.zstd==1.9.0; python_version >= "3.10" and python_version < "3.14"\n'
        )
    metadata = (
        f"Metadata-Version: 2.4\nName: {package.name}\nVersion: {package.wheel_version}\n"
        f"Summary: Unofficial version manager for {', '.join(commands)}\n"
        f"Requires-Python: >=3.9\n{requirements}"
        f"Project-URL: Upstream releases, {manager.source.url}\n"
        f"Project-URL: Source, {SOURCE}\n"
        "Description-Content-Type: text/markdown\n\n" + package.readme
    )
    files = {
        f"{module}/__init__.py": source,
        f"{info}/entry_points.txt": scripts,
        f"{info}/METADATA": metadata.encode(),
        f"{info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: venv-recipes/5\nRoot-Is-Purelib: true\n"
            "Tag: py3-none-any\n"
        ).encode(),
        f"{info}/upstream.json": raw,
    }
    root = Path(__file__).parent
    for part in _RUNTIME_FILES:
        files[f"{module}/{part}"] = (root / part).read_text(encoding="utf-8").encode()
    if package.runtime.plugin is not None:
        files[f"{module}/plugin.py"] = package.runtime.plugin.encode()
    return name, pack(files, info)


def build(package: Package, output: Path) -> tuple[Path, str]:
    """Build the single universal wheel offline. Never replace an existing file."""
    name, data = render_manager(package)
    output.mkdir(parents=True, exist_ok=True)
    path = output / name
    with path.open("xb") as file:
        file.write(data)
    return path, digest(data)


def verify_manager(wheel: Path, manifest_sha256: str, readme: str) -> str:
    """Reconstruct without importing the recipe, wheel, or any packaged plugin."""
    require("[0-9a-f]{64}", manifest_sha256, "manager manifest SHA-256")
    with wheel.open("rb") as stream:
        data = bounded(stream, MAX_WHEEL)
    stem, suffix, extra = wheel.name.partition("-py3-none-any.whl")
    if not suffix or extra:
        raise ValueError("Expected a universal Python wheel")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        # Five dist-info files including RECORD, __init__.py and an optional plugin.
        if len(names) > len(_RUNTIME_FILES) + 7 or len(names) != len(set(names)):
            raise ValueError("Unexpected or duplicate manager entries")

        def read(path: str) -> bytes:
            entry = archive.getinfo(path)
            if entry.compress_type != zipfile.ZIP_STORED or entry.file_size > MIB:
                raise ValueError("Invalid manager evidence")
            return archive.read(entry)

        raw = read(f"{stem}.dist-info/upstream.json")
        if digest(raw) != manifest_sha256:
            raise ValueError("SHA-256 mismatch: manager manifest")
        doc = json.loads(raw)
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
            raise ValueError(
                "Unsupported manager manifest. Use its reviewed source revision."
            )
        policy = doc["runtime"]
        plugin_hash = policy.pop("plugin_sha256")
        plugin = None
        if plugin_hash is not None:
            contents = read(f"{module_name(doc['package'])}/plugin.py")
            if digest(contents) != plugin_hash:
                raise ValueError("SHA-256 mismatch: plugin.py")
            plugin = contents.decode()
    package = Package(
        name=doc["package"],
        version=doc["version"],
        revision=doc["revision"],
        license=doc["upstream_license"],
        runtime=Runtime(plugin=plugin, **policy),
        manager=Manager.from_settings(json.dumps(doc["manager"])),
        readme=readme,
    )
    name, expected = render_manager(package)
    if name != wheel.name or data != expected:
        raise ValueError("Manager differs from the canonical reconstruction")
    return digest(data)
