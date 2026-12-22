"""Build, inspect and reproduce a pure Python SDK manager without executing it."""

import io
import json
import os
import tempfile
import zipfile
from collections.abc import Sequence
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from . import SDK, Asset, Manager, Package, Runtime, filename, require
from ._download import Inventory, Target, payload_entries, receive
from ._releases import exact_version, sha256
from ._sdk_tree import write_tree
from .platforms import is_windows
from .runtime import SOURCE, module_name
from .sdk import wheel_parts
from .sources import MIB, check, digest, local
from .wheel import pack


def measure(target: Target, hosts: tuple[str, ...], directory: Path | None) -> Target:
    """Derive a stable receipt from the approved archive without running the SDK."""
    inventory = Inventory(None, is_windows(target.tag))
    source = directory / filename(target.url) if directory is not None else None
    with tempfile.TemporaryFile() as archive:
        receive(target, hosts, source, archive)
        with closing(payload_entries(target, archive)) as entries:
            _, commands, _, _ = write_tree(
                inventory,
                entries,
                target.root,
                target.executables,
                is_windows(target.tag),
            )
    receipt = digest(inventory.receipt(target.sha256, commands))
    return replace(target, receipt_sha256=receipt)


def sdk_hash(package: Package, tag: str, directory: Path | None) -> str:
    sdk = package.targets.get(tag)
    if not isinstance(sdk, SDK):
        raise ValueError("Expected a fixed SDK target")
    executables = dict(zip(sdk.commands, sdk.executables(tag), strict=True))
    target = Target(tag, sdk.url, sdk.sha256, sdk.root, executables, package.version)
    return measure(target, (), directory).lock()["receipt_sha256"]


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
    manager: Manager, target: Target, output: Path, directory: Path | None
) -> tuple[Path, str]:
    """Use the installed manager's origin and redirect policy for local builds too."""
    name = filename(target.url)
    dest = output / name
    output.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise FileExistsError(f"File already exists: {dest}")
    source = directory / name if directory is not None else None
    with tempfile.TemporaryDirectory(dir=output) as temp:
        path = Path(temp) / name
        with path.open("x+b") as file:
            receive(target, manager.redirect_hosts, source, file)
        os.link(path, dest)
    return dest, target.sha256


def local_sdk(package: Package, targets: Sequence[Target]) -> Package:
    manager = package.manager
    if not manager or not targets:
        raise ValueError("Expected a manager and resolved SDKs")
    version = targets[0].version
    if not all(part.isdigit() for part in version.split(".")) or any(
        t.version != version for t in targets
    ):
        raise ValueError("Local SDK wheels require one numeric release")
    assets: dict[str, Asset | SDK] = {}
    for t in targets:
        if t.layout:
            assets[t.tag] = Asset(
                t.url,
                t.layout.binary,
                t.layout.license_file,
                t.sha256,
                t.layout.license_section,
            )
        else:
            assets[t.tag] = SDK(t.url, t.root, tuple(t.executables), t.sha256)
    return Package(
        name=package.name + ("-binary" if all(t.layout for t in targets) else "-sdk"),
        version=version,
        license=package.license,
        targets=assets,
        release_url=manager.source.release_url(version),
        runtime=package.runtime,
        local_only=True,
    )


def manifest(package: Package) -> bytes:
    """Bind the manager version, release provider, templates and launcher policy."""
    if package.manager is None or package.runtime is None:
        raise ValueError("This recipe does not declare a manager")
    spec = {
        "schema": package.manager.schema,
        "package": package.name,
        "version": package.version,
        "revision": package.revision,
        "upstream_license": package.license,
        "runtime": package.runtime.manifest(),
        "manager": package.manager.settings(),
    }
    return (json.dumps(spec, indent=2, sort_keys=True) + "\n").encode()


def render_manager(package: Package) -> tuple[str, bytes]:
    raw = manifest(package)
    if len(raw) > MIB:
        raise ValueError("Manager manifest exceeds 1 MiB")
    if package.readme is None:
        raise ValueError("A manager requires a README describing first use")
    assert package.runtime is not None and package.manager is not None
    manager = package.manager
    stem, tag, name = wheel_parts(package, "any")
    module = module_name(package.name)
    info = f"{stem}.dist-info"
    settings = json.dumps(
        package.runtime.settings(), sort_keys=True, separators=(",", ":")
    )
    policy = json.dumps(manager.settings(), sort_keys=True, separators=(",", ":"))
    source = (
        "from ._commands import Commands\n"
        "from ._manager import Manager\n"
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
    commands = sorted({cmd for sdk in manager.targets.values() for cmd in sdk.commands})
    for i, command in enumerate(commands):
        scripts.append(f"{command} = {module}:run_{i}")
        source += f"\n\ndef run_{i}():\n    return _commands.run({command!r})\n"

    requirements = ""
    if any(t.archive.endswith(".tar.zst") for t in manager.targets.values()):
        requirements = (
            'Requires-Dist: backports.zstd==1.3.0; python_version < "3.10"\n'
            'Requires-Dist: backports.zstd==1.9.0; python_version >= "3.10" and python_version < "3.14"\n'
        )
    metadata = (
        f"Metadata-Version: 2.4\nName: {package.name}\nVersion: {package.wheel_version}\n"
        f"Summary: Unofficial SDK version manager for {', '.join(commands)}\n"
        f"Requires-Python: >=3.9\n{requirements}"
        f"Project-URL: Upstream releases, {manager.source.url}\n"
        f"Project-URL: Source, {SOURCE}\n"
        "Description-Content-Type: text/markdown\n\n" + package.readme
    )
    files = {
        f"{module}/__init__.py": source.encode(),
        f"{info}/entry_points.txt": ("\n".join(scripts) + "\n").encode(),
        f"{info}/METADATA": metadata.encode(),
        f"{info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: venv-recipes/4\nRoot-Is-Purelib: true\n"
            f"Tag: {tag}\n"
        ).encode(),
        f"{info}/upstream.json": raw,
    }
    parts = (
        "_runtime.py",
        "archives.py",
        "_sdk_tree.py",
        "_download.py",
        "_transfer.py",
        "_progress.py",
        "_releases.py",
        "_manager.py",
        "_selection.py",
        "_commands.py",
        "_parallel.py",
    )
    root = Path(__file__).parent
    # Published files are immutable. Reproduce earlier releases from their
    # original source templates, independently of the wheel under inspection.
    for part in (*parts, *(("_binary.py",) if manager.schema >= 3 else ())):
        source_file = root / part
        if manager.schema == 2 and part in {
            "_manager.py",
            "_download.py",
            "_releases.py",
        }:
            source_file = root / "_compat" / "v2" / (part + ".txt")
        files[f"{module}/{part}"] = source_file.read_text(encoding="utf-8").encode()
    if package.runtime.plugin is not None:
        files[f"{module}/plugin.py"] = package.runtime.plugin.encode()
    return name, pack(files, info)


def verify_manager(wheel: Path, manifest_sha256: str, readme: str) -> str:
    """Reconstruct without importing the recipe, wheel, or any bundled plugin."""
    require("[0-9a-f]{64}", manifest_sha256, "manager manifest SHA-256")
    data = local(wheel, 4 * MIB)
    stem, suffix, extra = wheel.name.partition("-py3-none-any.whl")
    if not suffix or extra:
        raise ValueError("Expected a universal Python wheel")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        if len(names) > 20 or len(names) != len(set(names)):
            raise ValueError("Unexpected or duplicate manager entries")

        def read(path: str) -> bytes:
            entry = archive.getinfo(path)
            if entry.compress_type != zipfile.ZIP_STORED or entry.file_size > MIB:
                raise ValueError("Invalid manager evidence")
            return archive.read(entry)

        raw = read(f"{stem}.dist-info/upstream.json")
        check(raw, manifest_sha256, "manager manifest")
        doc = json.loads(raw)
        policy = doc["runtime"]
        plugin_hash = policy.pop("plugin_sha256")
        plugin = None
        if plugin_hash is not None:
            contents = read(f"{module_name(doc['package'])}/plugin.py")
            check(contents, plugin_hash, "plugin.py")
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
