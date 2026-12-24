from pathlib import Path

from scripts.validate_storage import NativeCheck


def exercise(check: NativeCheck) -> list[Path]:
    assert check.version in check.run("rclone", "version")
    paths = check.run("rclone", "config", "paths")
    for path in ("data/rclone", "tmp", "config/rclone.conf"):
        assert str(check.state / path) in paths, paths
    check.run("rclone", "config", "create", "localdemo", "local", "--non-interactive")
    config = check.work / "custom.conf"
    log = check.work / "external log.txt"
    check.run(
        "rclone",
        "config",
        "create",
        "other",
        "local",
        "--non-interactive",
        "--config",
        config,
    )
    check.run("rclone", "listremotes", "-vv", "--config", config, "--log-file", log)
    protected = check.state / "data/rclone/pending"
    protected.write_bytes(b"unsent")
    report = check.run(check.name, "clean")
    assert str(config) in report and str(log) in report, report
    return [config, log, protected, check.state / "config/rclone.conf"]
