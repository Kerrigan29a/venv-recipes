"""Build a manager and verify its bytes without installing it or fetching an SDK."""

import subprocess
import sys
import tempfile
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from venv_recipes import GitHubReleases, Manager, Package, Runtime, SDKTemplate
from venv_recipes.manager import build, manifest, render_manager, verify_manager
from venv_recipes.wheel import digest, pack

TAG = "linux_x86_64"
SOURCE = GitHubReleases("example/demo")
PROJECT = "demo-manager"
README = "An unofficial download.\n"


class WheelTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.template = SDKTemplate("demo.tar.gz", "demo", ("tool", "other"))
        self.manager = Manager(SOURCE, {TAG: self.template}, ("assets.example.org",))
        self.package = Package(
            PROJECT,
            "1.2.3",
            "MIT",
            self.manager,
            runtime=Runtime(plugin="raise RuntimeError('never import')\n"),
            readme=README,
        )
        self.manifest_pin = digest(manifest(self.package))

    def build(self) -> tuple[Path, str]:
        return build(self.package, self.root / "dist")

    def test_build_offline_and_verify_without_importing(self) -> None:
        with patch("urllib.request.build_opener") as network:
            wheel, sha = self.build()
            self.assertEqual(wheel.name, "demo_manager-1.2.3-py3-none-any.whl")
            self.assertEqual(
                render_manager(self.package), (wheel.name, wheel.read_bytes())
            )
            self.assertEqual(verify_manager(wheel, self.manifest_pin, README), sha)
            network.assert_not_called()
        with zipfile.ZipFile(wheel) as z:
            prefix = "demo_manager-1.2.3.dist-info/"
            info = z.read(prefix + "METADATA").decode()
            self.assertIn("Project-URL: Upstream releases, " + SOURCE.url, info)
            self.assertEqual(info.count("Requires-Dist:"), 1)
            self.assertIn("Requires-Dist: ansi-footer==0.9.0\n", info)
            self.assertIn("Root-Is-Purelib: true", z.read(prefix + "WHEEL").decode())
            scripts = z.read(prefix + "entry_points.txt").decode()
            for name in ("tool", "other", PROJECT + "-clean", PROJECT):
                self.assertIn(f"{name} = ", scripts)
            self.assertEqual(z.read(prefix + "upstream.json"), manifest(self.package))
            self.assertFalse(any("/bin/" in name for name in z.namelist()))

    def test_untrusted_code_even_with_an_updated_record_is_rejected(self) -> None:
        wheel, _ = self.build()
        with zipfile.ZipFile(wheel) as z:
            files = {
                path: z.read(path)
                for path in z.namelist()
                if not path.endswith("/RECORD")
            }
        for path, error in (
            ("unsafe.pth", "Unexpected or duplicate manager entries"),
            ("_venv_recipes_demo_manager/_download.py", "canonical"),
            ("_venv_recipes_demo_manager/_terminal.py", "canonical"),
            ("_venv_recipes_demo_manager/plugin.py", "SHA-256 mismatch: plugin"),
        ):
            with self.subTest(path=path):
                data = pack(
                    {**files, path: b"raise RuntimeError()"},
                    "demo_manager-1.2.3.dist-info",
                )
                wheel.write_bytes(data)
                with self.assertRaisesRegex(ValueError, error):
                    verify_manager(wheel, self.manifest_pin, README)

    def test_pins_bind_release_policy_and_platforms(self) -> None:
        wheel, _ = self.build()
        with self.assertRaisesRegex(ValueError, "canonical"):
            verify_manager(wheel, self.manifest_pin, "Different")
        for changed in (
            replace(
                self.package,
                manager=replace(self.manager, source=GitHubReleases("other/demo")),
            ),
            replace(
                self.package,
                manager=replace(self.manager, redirect_hosts=("other.org",)),
            ),
            replace(self.package, runtime=Runtime()),
            replace(
                self.package,
                manager=replace(
                    self.manager, targets={TAG: replace(self.template, root="new")}
                ),
            ),
            replace(
                self.package,
                manager=replace(self.manager, asset_versions={"1.2.3": "1.0.0"}),
            ),
        ):
            with self.assertRaisesRegex(ValueError, "manifest"):
                verify_manager(wheel, digest(manifest(changed)), README)

    def test_cli_writes_an_installable_local_pin(self) -> None:
        wheel, sha = self.build()
        readme = self.root / "README.md"
        readme.write_text(README)
        lock = self.root / "file.txt"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "venv_recipes",
                "verify-manager",
                str(wheel),
                "--manifest-sha256",
                self.manifest_pin,
                "--readme",
                str(readme),
                "--requirements",
                str(lock),
            ],
            check=True,
            stdout=subprocess.PIPE,
        )
        self.assertEqual(lock.read_text(), f"{wheel.as_uri()} --hash=sha256:{sha}\n")

    def test_reject_ambiguous_or_incomplete_declarations(self) -> None:
        with self.assertRaisesRegex(ValueError, "templates"):
            Manager(SOURCE, {})
        with self.assertRaisesRegex(ValueError, "redirect"):
            replace(self.manager, redirect_hosts=("*.example.org",))
        with self.assertRaisesRegex(ValueError, "conflicts"):
            replace(
                self.package,
                manager=replace(
                    self.manager,
                    targets={TAG: replace(self.template, commands=(PROJECT,))},
                ),
            )
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            Manager(
                SOURCE,
                dict.fromkeys(
                    ("macosx_12_0_arm64", "macosx_14_0_arm64"), self.template
                ),
            )
        with self.assertRaisesRegex(ValueError, "README"):
            render_manager(replace(self.package, readme=None))
