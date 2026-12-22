"""Generate fixed, reproducible launchers and package descriptions."""

from pathlib import Path

from . import SDK, Package


def runtime_files(package: Package, tag: str, info: str) -> dict[str, bytes]:
    profile = package.runtime
    if profile is None:
        return {}
    target = package.targets[tag]
    commands = target.commands if isinstance(target, SDK) else (target.command,)
    module = "_wheel_recipes_" + package.name.replace("-", "_")
    source = Path(__file__).with_name("_runtime.py").read_text(encoding="utf-8")
    entries = ["[console_scripts]"]
    for i, command in enumerate(commands):
        entries.append(f"{command.removesuffix('.exe')} = {module}:run_{i}")
        source += f"\n\ndef run_{i}():\n    return launch({package.name!r}, {profile!r}, {command!r})\n"
    entries.append(f"{package.name}-clean = {module}:cleanup")
    source += f"\n\ndef cleanup():\n    clean({package.name!r}, {profile!r})\n"
    return {
        module + ".py": source.encode(),
        info + "/entry_points.txt": ("\n".join(entries) + "\n").encode(),
    }


def description(package: Package) -> str:
    header = "Requires-Python: >=3.9\n" if package.runtime else ""
    return (
        header + "Project-URL: Source, https://github.com/Kerrigan29a/pypi_tools\n"
        "Description-Content-Type: text/markdown\n\n"
        "Unofficial redistribution. A normal pip or uv install skips the comparison "
        "with the original release. [Verify the wheel before installation]"
        "(https://github.com/Kerrigan29a/pypi_tools/blob/main/docs/security.md).\n\n"
        + (package.readme or f"# {package.name}\n")
    )
