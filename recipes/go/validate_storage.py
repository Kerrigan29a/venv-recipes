import json
from pathlib import Path

from scripts.validate_storage import NativeCheck


def exercise(check: NativeCheck) -> list[Path]:
    assert check.version in check.run("go", "version")
    settings = json.loads(
        check.run(
            "go",
            "env",
            "-json",
            "GOROOT",
            "GOPATH",
            "GOMODCACHE",
            "GOCACHE",
            "GOENV",
            "GOTMPDIR",
            "GOTELEMETRYDIR",
        )
    )
    for name, value in settings.items():
        assert Path(value).resolve().is_relative_to(check.state), (name, value)
    check.run("go", "mod", "init", "example.test/probe")
    src = check.work / "main.go"
    src.write_text("package main\nfunc main(){}\n", encoding="utf-8")
    output = check.work / ("output with spaces" + check.suffix)
    check.run("go", "build", "-o", output, ".")
    module = check.work / "go.mod"
    report = check.run(check.name, "clean")
    assert str(module) in report and str(output) in report, report
    assert output.stat().st_size > 0
    return [module, src, output]
