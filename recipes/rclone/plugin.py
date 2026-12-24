"""Report changed local configuration and log files without inspecting remotes."""

from __future__ import annotations

from pathlib import Path


def watch_files(command: str, args: list[str], env: dict[str, str]) -> list[Path]:
    files = {"--log-file": env.get("RCLONE_LOG_FILE", ""), "--config": ""}
    options = iter(args[1:])
    for arg in options:
        if arg == "--":
            break
        name, sep, value = arg.partition("=")
        if name in files:
            files[name] = value if sep else next(options, "")
    return [Path(value) for value in files.values() if value and value != "-"]
