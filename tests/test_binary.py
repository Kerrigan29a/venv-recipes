"""A command-only manager installs two regular members in a normalized tree."""

import io
import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from venv_recipes import BinaryTemplate, GitHubReleases, LicenseSection, Manager
from venv_recipes._binary import license_excerpt, selected_entries
from venv_recipes._download import Inventory, select_host
from venv_recipes._sdk_tree import MIB, Entry, write_tree
from venv_recipes.wheel import digest

TEMPLATE = BinaryTemplate(
    "demo-{version}.zip", "demo-{version}/bin/demo", "demo-{version}/LICENSE"
)
LAYOUT = TEMPLATE.layout("1.2")
TAG = "manylinux_2_17_x86_64"
SOURCE = GitHubReleases("example/demo", checksums="SHA256SUMS")


def command(data: bytes = b"command") -> Entry:
    return Entry(LAYOUT.binary, True, io.BytesIO(data))


def notice() -> Entry:
    return Entry(LAYOUT.license_file, False, io.BytesIO(b"notice"))


def extract(*entries: Entry) -> Inventory:
    output = Inventory(None, False)
    write_tree(
        output,
        selected_entries(LAYOUT, iter(entries)),
        "payload",
        {"demo": "demo"},
        False,
    )
    return output


class CommandManagerTests(unittest.TestCase):
    def test_select_only_the_reviewed_executable_and_license(self) -> None:
        inventory = extract(
            Entry("unused"),
            Entry("other/bin/demo", True, io.BytesIO(b"wrong")),
            command(),
            notice(),
        )
        self.assertEqual(
            inventory.hashes,
            {"bin/demo": "x" + digest(b"command"), "LICENSE": "-" + digest(b"notice")},
        )
        self.assertEqual(inventory.sizes, {"bin/demo": 7, "LICENSE": 6})

    def test_missing_duplicate_link_unsafe_and_empty_members_are_rejected(self) -> None:
        broken = (
            (notice(),),
            (command(),),
            (notice(), notice(), command()),
            (notice(), command(), command()),
            (notice(), Entry(LAYOUT.binary, True, link="outside")),
            (notice(), Entry(LAYOUT.binary)),
            (notice(), Entry(LAYOUT.binary, False, io.BytesIO(b"demo"))),
            (notice(), command(b"")),
            (notice(), command(), Entry("../unexpected")),
            (notice(), command(), Entry("/tmp")),
        )
        for members in broken:
            with self.subTest(members=members), self.assertRaises(ValueError):
                extract(*members)

    def test_catalog_round_trip_and_host_ambiguity(self) -> None:
        windows = BinaryTemplate("demo-{version}.zip", "bin/demo.exe", "LICENSE")
        manager = Manager(SOURCE, {TAG: TEMPLATE, "win_amd64": windows})
        self.assertEqual(Manager.from_settings(json.dumps(manager.settings())), manager)
        self.assertEqual(manager.target(TAG, "1.2", "a" * 64).layout, LAYOUT)
        self.assertEqual(
            manager.target("win_amd64", "1.2", "a" * 64).executables,
            {"demo": "demo.exe"},
        )
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            Manager(SOURCE, {TAG: TEMPLATE, "linux_x86_64": TEMPLATE})
        for tag, template in [(TAG, windows), ("win_amd64", TEMPLATE)]:
            with self.assertRaisesRegex(ValueError, "suffix"):
                Manager(SOURCE, {tag: template})
        for selector in (TAG, "../x", "a b", ""):
            with self.assertRaises(ValueError):
                replace(manager, archives={selector: TEMPLATE})
        with self.assertRaisesRegex(ValueError, "one release provider"):
            Manager.from_settings(
                json.dumps({**manager.settings(), "json_releases": {}})
            )

    def test_member_names_and_extensions_do_not_accept_arbitrary_templates(
        self,
    ) -> None:
        for path in (
            "../demo",
            "bin/demo-{version}",
            "bin/{other}",
            "x/{version}/{version}/demo",
            "/demo",
            "x\\demo",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                replace(TEMPLATE, binary=path)
        with self.assertRaises(ValueError):
            replace(TEMPLATE, archive="demo.exe")
        with self.assertRaises(ValueError):
            replace(TEMPLATE, license_file=TEMPLATE.binary)

    def test_processor_aliases_prefer_a_direct_match(self) -> None:
        with (
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="armv7l"),
        ):
            hosts = {"linux-armv6l": "linux_armv6l"}
            self.assertEqual(select_host(hosts), "linux_armv6l")
            self.assertEqual(
                select_host({**hosts, "linux-armv7l": "linux_armv7l"}), "linux_armv7l"
            )
        with (
            patch("platform.system", return_value="Windows"),
            patch("platform.machine", return_value="x86"),
        ):
            self.assertEqual(select_host({"windows-i686": "win32"}), "win32")

    def test_license_section_rejects_ambiguous_or_empty_text(self) -> None:
        section = LicenseSection("License", "Credits")
        for data in (
            b"License\nText",
            b"Credits\nText\nLicense",
            b"License\nText\nLicense\nCredits",
            b"License\nText\nCredits\nCredits",
            b"License\n\nCredits",
            b"License\n" + b"x" * MIB + b"\nCredits",
        ):
            with self.subTest(prefix=data[:24]), self.assertRaises(ValueError):
                license_excerpt(data, section)
        for heading in ("", " ", "Credits", "License\nCredits"):
            with self.subTest(heading=heading), self.assertRaises(ValueError):
                LicenseSection(heading, "Credits")
