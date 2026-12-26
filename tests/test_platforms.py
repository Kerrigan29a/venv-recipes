"""Host constraints belong to the upstream executable and its release policy."""

import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from venv_recipes import GitHubReleases, Manager, SDKTemplate

TAG = "linux_x86_64"
TEMPLATE = SDKTemplate("demo.zip", "demo", ("demo",))
MANAGER = Manager(GitHubReleases("example/demo"), {TAG: TEMPLATE})


class PlatformTests(unittest.TestCase):
    def test_native_tags_and_processor_aliases(self) -> None:
        for system, machine, tag in (
            ("Windows", "x86", "win32"),
            ("Windows", "AMD64", "win_amd64"),
            ("Windows", "ARM64", "win_arm64"),
            ("Linux", "armv7l", "linux_armv6l"),
            ("Linux", "armv8l", "linux_armv7l"),
            ("Linux", "aarch64", "manylinux_2_17_aarch64"),
        ):
            with (
                self.subTest(system=system, machine=machine),
                patch("platform.system", return_value=system),
                patch("platform.machine", return_value=machine),
            ):
                self.assertEqual(replace(MANAGER, targets={tag: TEMPLATE}).host(), tag)

    def test_direct_match_precedes_arm_compatibility(self) -> None:
        targets = dict.fromkeys(("linux_armv6l", "linux_armv7l"), TEMPLATE)
        with (
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="armv7l"),
        ):
            self.assertEqual(replace(MANAGER, targets=targets).host(), "linux_armv7l")

    def test_macos_checks_the_minimum_of_the_matching_tag(self) -> None:
        tag = "macosx_13_0_arm64"
        manager = replace(MANAGER, targets={tag: TEMPLATE})
        with (
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="arm64"),
            patch("platform.mac_ver") as mac_version,
        ):
            with self.assertRaisesRegex(ValueError, "Unsupported host"):
                MANAGER.host()
            mac_version.assert_not_called()
            mac_version.return_value = ("12.5", (), "")
            with self.assertRaisesRegex(ValueError, "macOS"):
                manager.host()
            mac_version.return_value = ("13.0", (), "")
            self.assertEqual(manager.host(), tag)

    def test_explicit_glibc_requirement(self) -> None:
        manager = replace(MANAGER, minimum_glibc={TAG: "2.28"})
        self.assertEqual(Manager.from_settings(json.dumps(manager.settings())), manager)
        with (
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch("os.confstr", create=True) as glibc,
        ):
            for version in (None, "musl 1.2", "glibc 2.9", "glibc 2.17"):
                glibc.return_value = version
                with (
                    self.subTest(version=version),
                    self.assertRaisesRegex(ValueError, "glibc 2.28"),
                ):
                    manager.host()
            for version in ("glibc 2.28", "glibc 2.39"):
                glibc.return_value = version
                self.assertEqual(manager.host(), TAG)
            glibc.side_effect = ValueError()
            with self.assertRaisesRegex(ValueError, "glibc"):
                manager.host()

    def test_static_commands_need_no_libc_probe_and_keep_existing_lock_ids(
        self,
    ) -> None:
        with (
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
            patch("os.confstr", create=True, side_effect=AssertionError),
        ):
            for tag in (TAG, "manylinux_2_17_x86_64"):
                manager = replace(MANAGER, targets={tag: TEMPLATE})
                self.assertEqual(manager.host(), tag)
            with patch("sys.maxsize", 2**31 - 1):
                with self.assertRaisesRegex(ValueError, "linux-i686"):
                    MANAGER.host()

    def test_invalid_or_unrelated_constraints(self) -> None:
        for host, version in (
            (TAG, ""),
            (TAG, "x.y"),
            (TAG, "2"),
            ("linux_ppc64", "2.31"),
            ("win_amd64", "2.31"),
        ):
            with (
                self.subTest(host=host, version=version),
                self.assertRaises(ValueError),
            ):
                replace(
                    MANAGER,
                    targets={TAG: TEMPLATE, "win_amd64": TEMPLATE},
                    minimum_glibc={host: version},
                )

    def test_archive_selector_is_never_an_automatic_target(self) -> None:
        manager = replace(MANAGER, archives={"freebsd-amd64": TEMPLATE})
        with (
            patch("platform.system", return_value="FreeBSD"),
            patch("platform.machine", return_value="amd64"),
            self.assertRaisesRegex(ValueError, "Unsupported host"),
        ):
            manager.host()
        self.assertEqual(manager.filename("freebsd-amd64", "1.2.3"), TEMPLATE.archive)
