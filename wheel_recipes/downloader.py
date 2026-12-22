"""Build and independently reproduce a small, pure Python SDK downloader."""

import io
import json
import tempfile
import zipfile
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from . import SDK, Downloader, Package, Runtime, filename, require
from ._download import Inventory, Target, host_key, receive
from ._sdk_tree import archive_entries, write_tree
from .platforms import is_windows
from .runtime import SOURCE, module_name
from .sdk import wheel_parts
from .sources import MIB, check, digest, local
from .wheel import pack


def sdk_hash(package: Package, tag: str, directory: Path | None) -> str:
    """Derive a stable receipt from the pinned SDK without executing any of it."""
    sdk = package.targets.get(tag)
    if not isinstance(sdk, SDK):
        raise ValueError("Expected a fixed SDK target")
    inventory = Inventory(None, is_windows(tag))
    executables = dict(zip(sdk.commands, sdk.executables(tag), strict=True))
    target = Target(tag, sdk.url, sdk.sha256, sdk.root, executables, "")
    hosts = package.downloader.redirect_hosts if package.downloader else ()
    source = directory / filename(sdk.url) if directory is not None else None
    with tempfile.TemporaryFile() as archive:
        receive(target, hosts, source, archive)
        with closing(archive_entries(sdk.url, archive)) as entries:
            _, commands, _, _ = write_tree(
                inventory, entries, sdk.root, executables, is_windows(tag)
            )
    return digest(inventory.receipt(sdk.sha256, commands))


def manifest(package: Package) -> bytes:
    """Bind the host selection, archive pins and launcher policy to one digest."""
    if package.downloader is None or package.runtime is None:
        raise ValueError("This recipe does not declare a downloader")
    targets = {}
    for tag, sdk in package.targets.items():
        if not isinstance(sdk, SDK):
            raise ValueError("Expected an SDK")
        host = host_key(tag)
        if host in targets:
            raise ValueError(f"Ambiguous SDK selection for {host}")
        targets[host] = {
            "tag": tag,
            "receipt_sha256": package.downloader.receipts[tag],
            **asdict(sdk),
        }
    spec = {
        "schema": 1,
        "package": package.name,
        "version": package.version,
        "revision": package.revision,
        "upstream_license": package.license,
        "release_url": package.release_url,
        "runtime": package.runtime.manifest(),
        "redirect_hosts": package.downloader.redirect_hosts,
        "targets": targets,
    }
    return (json.dumps(spec, indent=2, sort_keys=True) + "\n").encode()


def render_downloader(package: Package) -> tuple[str, bytes]:
    raw = manifest(package)
    if len(raw) > MIB:
        raise ValueError("Downloader manifest exceeds 1 MiB")
    if package.readme is None:
        raise ValueError("A downloader requires a README describing first use")
    assert package.runtime is not None and package.downloader is not None
    stem, tag, filename = wheel_parts(package, "any")
    module = module_name(package.name)
    info = f"{stem}.dist-info"
    settings = json.dumps(
        package.runtime.settings(), sort_keys=True, separators=(",", ":")
    )
    source = (
        "from ._download import Installer, Target\n"
        "from ._runtime import Launcher\n\n"
        f"_launcher = Launcher.from_settings({package.name!r}, "
        f"{settings!r}, {package.runtime.plugin is not None})\n"
        "_targets = {\n"
    )
    commands: set[str] = set()
    for platform, target in sorted(package.targets.items()):
        assert isinstance(target, SDK)
        commands.update(target.commands)
        executables = dict(
            zip(target.commands, target.executables(platform), strict=True)
        )
        source += (
            f"    {host_key(platform)!r}: Target({platform!r}, {target.url!r}, "
            f"{target.sha256!r}, {target.root!r}, {executables!r}, "
            f"{package.downloader.receipts[platform]!r}),\n"
        )
    source += (
        "}\n"
        f"_installer = Installer(_launcher, _targets, {package.downloader.redirect_hosts!r})\n"
        "\n\ndef fetch():\n    return _installer.run()\n"
        "\n\ndef cleanup():\n    _launcher.clean()\n"
    )
    scripts = [
        "[console_scripts]",
        f"{package.name}-fetch = {module}:fetch",
        f"{package.name}-clean = {module}:cleanup",
    ]
    for i, command in enumerate(sorted(commands)):
        scripts.append(f"{command} = {module}:run_{i}")
        source += f"\n\ndef run_{i}():\n    return _installer.run({command!r})\n"

    requirements = ""
    if any(t.url.endswith(".tar.zst") for t in package.targets.values()):
        requirements = (
            'Requires-Dist: backports.zstd==1.3.0; python_version < "3.10"\n'
            'Requires-Dist: backports.zstd==1.9.0; python_version >= "3.10" and python_version < "3.14"\n'
        )
    metadata = (
        f"Metadata-Version: 2.4\nName: {package.name}\nVersion: {package.wheel_version}\n"
        f"Summary: Unofficial SDK downloader for {', '.join(sorted(commands))}\n"
        f"Requires-Python: >=3.9\n{requirements}"
        f"Project-URL: Upstream release, {package.release_url}\n"
        f"Project-URL: Source, {SOURCE}\n"
        "Description-Content-Type: text/markdown\n\n" + package.readme
    )
    files = {
        f"{module}/__init__.py": source.encode(),
        f"{info}/entry_points.txt": ("\n".join(scripts) + "\n").encode(),
        f"{info}/METADATA": metadata.encode(),
        f"{info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: wheel-recipes/3\nRoot-Is-Purelib: true\n"
            f"Tag: {tag}\n"
        ).encode(),
        f"{info}/upstream.json": raw,
    }
    for part in (
        "_runtime.py",
        "archives.py",
        "_sdk_tree.py",
        "_download.py",
        "_progress.py",
    ):
        files[f"{module}/{part}"] = (
            Path(__file__).with_name(part).read_text(encoding="utf-8").encode()
        )
    if package.runtime.plugin is not None:
        files[f"{module}/plugin.py"] = package.runtime.plugin.encode()
    return filename, pack(files, info)


def verify_downloader(wheel: Path, manifest_sha256: str, readme: str) -> str:
    """Reconstruct without importing the recipe, wheel, or any bundled plugin."""
    require("[0-9a-f]{64}", manifest_sha256, "downloader manifest SHA-256")
    data = local(wheel, 4 * MIB)
    stem, suffix, extra = wheel.name.partition("-py3-none-any.whl")
    if not suffix or extra:
        raise ValueError("Expected a universal Python wheel")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        if len(names) > 16 or len(names) != len(set(names)):
            raise ValueError("Unexpected or duplicate downloader entries")

        def read(path: str) -> bytes:
            entry = archive.getinfo(path)
            if entry.compress_type != zipfile.ZIP_STORED or entry.file_size > MIB:
                raise ValueError("Invalid downloader evidence")
            return archive.read(entry)

        raw = read(f"{stem}.dist-info/upstream.json")
        check(raw, manifest_sha256, "downloader manifest")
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
        release_url=doc["release_url"],
        runtime=Runtime(plugin=plugin, **policy),
        downloader=Downloader(
            receipts={
                target["tag"]: target["receipt_sha256"]
                for target in doc["targets"].values()
            },
            redirect_hosts=tuple(doc["redirect_hosts"]),
        ),
        readme=readme,
        targets={
            target["tag"]: SDK(
                target["url"],
                target["root"],
                tuple(target["commands"]),
                target["sha256"],
            )
            for target in doc["targets"].values()
        },
    )
    name, expected = render_downloader(package)
    if name != wheel.name or data != expected:
        raise ValueError("Downloader differs from the canonical reconstruction")
    return digest(data)
