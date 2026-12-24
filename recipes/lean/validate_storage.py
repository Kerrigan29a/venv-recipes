from pathlib import Path

from scripts.validate_storage import NativeCheck


def exercise(check: NativeCheck) -> list[Path]:
    assert check.version in check.run("lean", "--version")
    project = check.work / "lake project"
    project.mkdir()
    (project / "lakefile.toml").write_text(
        'name = "Scratch"\ndefaultTargets = ["Scratch"]\n[[lean_lib]]\nname = "Scratch"\n',
        encoding="utf-8",
    )
    source = project / "Scratch.lean"
    source.write_text("def square (i : Nat) := i*i\n", encoding="utf-8")
    check.run("lake", f"--dir={project}", "build")
    build = project / ".lake/build"
    artifact = build / "lib/lean/Scratch.olean"
    generated = build / "lib/lean/Scratch.ilean"
    manifest = project / "lake-manifest.json"
    assert artifact.is_file() and generated.is_file() and manifest.is_file()
    report = check.run(check.name, "clean")
    assert str(build) in report and str(manifest) in report, report
    artifact.write_bytes(b"user change")
    user = build / "personal"
    user.write_bytes(b"user")
    check.run(check.name, "clean", "--project", project)
    assert generated.is_file()
    result = check.run(check.name, "clean", "--project", project, "--apply")
    assert "Keeping changed file" in result and not generated.exists(), result
    assert artifact.read_bytes() == b"user change"
    assert "15 B" in check.run(check.name, "clean")
    return [artifact, user, manifest, source]
