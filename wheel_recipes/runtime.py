"""Generate fixed, reproducible launchers and package descriptions."""

import json
from pathlib import Path

from . import SDK, Package

SOURCE = "https://github.com/Kerrigan29a/wheel-recipes"


def module_name(name: str) -> str:
    return "_wheel_recipes_" + name.replace("-", "_")


def upstream_link(package: Package, archive_url: str) -> str:
    """All wheels of a release share the same public link when configured."""
    if package.release_url is not None:
        return f"Project-URL: Upstream release, {package.release_url}\n"
    # Keep previously published packages reproducible.
    return f"Project-URL: Upstream archive, {archive_url}\n"


def runtime_files(package: Package, tag: str, info: str) -> dict[str, bytes]:
    runtime = package.runtime
    if runtime is None:
        return {}
    target = package.targets[tag]
    commands = target.executables(tag) if isinstance(target, SDK) else (target.command,)
    module = module_name(package.name)
    source = Path(__file__).with_name("_runtime.py").read_text(encoding="utf-8")
    settings = json.dumps(runtime.settings(), sort_keys=True, separators=(",", ":"))
    source += (
        f"\n\n_launcher = Launcher.from_settings({package.name!r}, "
        f"{settings!r}, {runtime.plugin is not None})\n"
    )
    entries = ["[console_scripts]"]
    for i, command in enumerate(commands):
        entries.append(f"{command.removesuffix('.exe')} = {module}:run_{i}")
        source += f"\n\ndef run_{i}():\n    return _launcher.launch({command!r})\n"
    entries.append(f"{package.name}-clean = {module}:cleanup")
    source += "\n\ndef cleanup():\n    _launcher.clean()\n"
    files = {
        module + "/__init__.py": source.encode(),
        info + "/entry_points.txt": ("\n".join(entries) + "\n").encode(),
    }
    if runtime.plugin is not None:
        files[module + "/plugin.py"] = runtime.plugin.encode()
    return files


def description(package: Package) -> str:
    header = "Requires-Python: >=3.9\n" if package.runtime else ""
    return (
        header + f"Project-URL: Source, {SOURCE}\n"
        "Description-Content-Type: text/markdown\n\n"
        "Unofficial redistribution. A normal pip or uv install skips the comparison "
        "with the original release. [Verify the wheel before installation]"
        "(https://github.com/Kerrigan29a/wheel-recipes/blob/main/docs/security.md).\n\n"
        + (package.readme or f"# {package.name}\n")
    )
