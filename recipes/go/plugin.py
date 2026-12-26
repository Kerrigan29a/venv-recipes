"""Identify module and workspace files that Go can update in a project."""

from __future__ import annotations

from pathlib import Path


def _build_output(options: list[str]) -> str | None:
    """Recognize the first explicit output name before the end of build options."""
    if options[0] != "build":
        return None
    arguments = iter(options[1:])
    for arg in arguments:
        if arg == "--":
            break
        name, sep, value = arg.partition("=")
        if name in ("-o", "--o"):
            output = value if sep else next(arguments, "")
            if not output or output.endswith(("/", "\\")):
                return None
            return output
    return None


def watch_files(command: str, args: list[str], env: dict[str, str]) -> list[Path]:
    if command not in ("go", "go.exe") or len(args) < 2:
        return []
    directory = Path.cwd()
    options = args[1:]
    if options[0] == "-C" and len(options) >= 2:
        directory /= options[1]
        options = options[2:]
    elif options[0].startswith("-C="):
        directory /= options[0][3:]
        options = options[1:]
    if not options or options[0] in ("version", "env", "help", "telemetry"):
        return []
    directory = directory.resolve()

    def nearest(name: str) -> Path:
        for parent in (directory, *directory.parents):
            if (parent / name).is_file():
                return parent / name
        return directory / name

    module = nearest("go.mod")
    files = [module, module.with_suffix(".sum")]
    workspace = env.get("GOWORK", "")
    if workspace != "off":
        work = Path(workspace) if workspace not in ("", "auto") else nearest("go.work")
        files.extend((work, Path(str(work) + ".sum")))
    if options[:2] == ["mod", "init"]:
        files.append(directory / "go.mod")
    if options[:2] == ["work", "init"]:
        files.append(directory / "go.work")
    output = _build_output(options)
    if output is not None:
        target = directory / output
        if not target.is_dir():
            files.append(target)
    return files
