from pathlib import Path

from scripts.validate_storage import NativeCheck


def exercise(check: NativeCheck) -> list[Path]:
    assert check.version in check.run("gh", "--version")
    check.run("gh", "config", "set", "prompt", "disabled")
    assert check.run("gh", "config", "get", "prompt") == "disabled"
    assert "keychain" in check.run(check.name, "clean")
    return [check.state / "config/gh/config.yml"]
