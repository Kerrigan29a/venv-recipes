"""Review the actual proposed bytes without changing a trusted approval."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from scripts import review
from venv_recipes import GitHubReleases, Manager, Package, Runtime, SDKTemplate
from venv_recipes.manager import manifest, render_manager
from venv_recipes.wheel import digest

SHA = "b" * 64
DEPS = f"ansi-footer==0.8.0 --hash=sha256:{SHA}\nwcwidth==0.8.5 --hash=sha256:{SHA}\n"


class ReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "demo"
        self.folder.mkdir()
        (self.folder / "recipe.py").touch()
        self.doc = self.folder / "README.md"
        self.pin = self.folder / "requirements.txt"
        self.catalog = self.root / "README.md"
        self.package = Package(
            "venv-demo",
            "2.0.0",
            "MIT",
            Manager(
                GitHubReleases("demo/demo"),
                {"linux_x86_64": SDKTemplate("demo.zip", "demo", ("demo",))},
            ),
            Runtime(),
            revision=1,
            readme=f"venv-demo==1.0\nvenv_demo-1.0-py3-none-any.whl --manifest-sha256 {SHA}\nUpstream 1.0\n",
        )

    def test_one_diff_proposes_consistent_pins_without_writing(self) -> None:
        self.catalog.write_text("| [A](demo/README.md) | old | command |\n")
        self.doc.write_text(self.package.readme or "")
        self.pin.write_text("old\n" + DEPS)
        with patch.object(review, "load", return_value=self.package):
            diff = review.review(self.root)
        expected = replace(self.package, readme=review.description(self.package))
        name, data = render_manager(expected)
        self.assertIn(name, diff)
        self.assertIn(digest(manifest(expected)), diff)
        self.assertIn(f"venv-demo==2.0.0.post1 --hash=sha256:{digest(data)}", diff)
        self.assertIn("test.pypi.org/project/venv-demo/2.0.0.post1/", diff)
        self.assertNotIn("+Upstream", diff)
        self.assertEqual(self.doc.read_text(), self.package.readme)
        self.assertEqual(self.pin.read_text(), "old\n" + DEPS)
        self.assertNotIn("post1", self.catalog.read_text())

    def test_reject_command_collisions_between_distributions(self) -> None:
        for name in ("Tool", "venv-first", "venv-first-clean"):
            owners: dict[str, str] = {}
            review.register_scripts(
                "first",
                b"[console_scripts]\ntool = entry\nvenv-first = manager\nvenv-first-clean = cleaner\n",
                owners,
            )
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "first and second"),
            ):
                review.register_scripts("second", f"{name} = other\n".encode(), owners)

    def test_decoder_version_marker_and_hash_are_required(self) -> None:
        decoder = 'decoder==1.2; python_version < "3.14"'
        headers = f"Name: demo\nRequires-Dist: ansi-footer==0.8.0\nRequires-Dist: {decoder}\n".encode()
        lock = f"{decoder} --hash=sha256:{SHA}\n"
        review.check_dependencies(headers, DEPS + lock)
        for invalid in (
            DEPS,
            DEPS + lock.replace("1.2", "1.3"),
            DEPS + lock.replace("<", ">"),
            DEPS + decoder,
            DEPS + lock.replace(SHA, "broken"),
            lock,
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                review.check_dependencies(headers, invalid)
